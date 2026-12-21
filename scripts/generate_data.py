"""Generate data/company.ttl: the fixed dataset the app loads.

Acme is a fictional software company. Everything here is made up and
generated from a fixed seed, so running this script again produces the same
file byte for byte. The app never runs it; it only reads the committed output.

    python scripts/generate_data.py            # writes data/company.ttl
    python scripts/generate_data.py --check    # fails if the file is out of date
"""
import argparse
import random
import re
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

from faker import Faker
from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace
from rdflib.namespace import FOAF, ORG

SEED = 20261218
EX = Namespace("http://example.org/")
OUT = Path(__file__).resolve().parent.parent / "data" / "company.ttl"

# ---------------------------------------------------------------- reference data

# Everyone's name comes from the English (US) name lists, so the people are easy to read and remember.
OFFICES = {  # key: (label, city, country, name locales with weights)
    "berlin":    ("Berlin office", "Berlin", "Germany", {"en_US": 1}),
    "london":    ("London office", "London", "United Kingdom", {"en_US": 1}),
    "bengaluru": ("Bengaluru office", "Bengaluru", "India", {"en_US": 1}),
    "austin":    ("Austin office", "Austin", "United States", {"en_US": 1}),
    "lisbon":    ("Lisbon office", "Lisbon", "Portugal", {"en_US": 1}),
}

SKILLS = {  # category key: (label, skills)
    "programming": ("Programming", ["Python", "TypeScript", "Go", "Java", "Rust", "SQL"]),
    "frontend":    ("Frontend & mobile", ["React", "CSS", "Mobile Development"]),
    "cloud":       ("Cloud & infrastructure", ["Kubernetes", "AWS", "Terraform", "Observability", "Security"]),
    "data":        ("Data & AI", ["Machine Learning", "Data Engineering", "Apache Spark", "dbt",
                                  "Statistics", "LLM Engineering", "Knowledge Graphs"]),
    "product":     ("Product & design", ["Product Discovery", "Roadmapping", "UX Research",
                                         "Interaction Design", "Figma", "Design Systems", "Accessibility"]),
    "gtm":         ("Go-to-market", ["Negotiation", "Account Management", "Pricing", "Content Strategy",
                                     "SEO", "Brand Strategy", "Market Research"]),
    "ops":         ("Operations & finance", ["Financial Modeling", "Forecasting", "Recruiting",
                                             "Compensation", "Compliance"]),
    "leadership":  ("Leadership", ["People Management", "Stakeholder Management", "Mentoring",
                                   "Public Speaking"]),
}

# key: (label, size, head title, IC titles, skill pool {skill: weight}, office weights)
DEPARTMENTS = {
    "engineering": ("Engineering", 40, "VP of Engineering",
                    ["Backend Engineer", "Frontend Engineer", "Platform Engineer", "Mobile Engineer",
                     "Site Reliability Engineer"],
                    {"Python": 5, "TypeScript": 6, "Go": 5, "Java": 3, "Rust": 1, "SQL": 5, "React": 5, "CSS": 3,
                     "Mobile Development": 2, "Kubernetes": 4, "AWS": 4, "Terraform": 3, "Observability": 3,
                     "Security": 2},
                    {"berlin": 4, "bengaluru": 4, "lisbon": 3, "london": 1, "austin": 1}),
    "data":        ("Data & AI", 16, "Head of Data & AI",
                    ["Data Scientist", "Data Engineer", "Machine Learning Engineer", "Analytics Engineer"],
                    {"Python": 8, "SQL": 7, "Machine Learning": 5, "Data Engineering": 5, "Apache Spark": 3,
                     "dbt": 3, "Statistics": 4, "LLM Engineering": 2, "Knowledge Graphs": 1, "AWS": 2},
                    {"berlin": 3, "bengaluru": 3, "london": 2, "lisbon": 1}),
    "product":     ("Product", 10, "Director of Product", ["Product Manager"],
                    {"Product Discovery": 6, "Roadmapping": 6, "UX Research": 2, "Stakeholder Management": 4,
                     "SQL": 2, "Market Research": 2, "Pricing": 1},
                    {"berlin": 3, "london": 2, "austin": 2, "lisbon": 1}),
    "design":      ("Design", 9, "Head of Design", ["Product Designer", "UX Researcher", "Design Technologist"],
                    {"Interaction Design": 6, "Figma": 7, "UX Research": 4, "Design Systems": 3,
                     "Accessibility": 1, "CSS": 2, "Brand Strategy": 1},
                    {"berlin": 2, "lisbon": 3, "london": 1}),
    "sales":       ("Sales", 15, "VP of Sales", ["Account Executive", "Account Manager", "Sales Engineer"],
                    {"Negotiation": 7, "Account Management": 7, "Pricing": 3, "Market Research": 2,
                     "Public Speaking": 3, "Stakeholder Management": 3},
                    {"austin": 4, "london": 3, "berlin": 2}),
    "marketing":   ("Marketing", 11, "Head of Marketing",
                    ["Content Marketer", "Growth Marketer", "Product Marketing Manager"],
                    {"Content Strategy": 6, "SEO": 4, "Brand Strategy": 4, "Market Research": 3,
                     "Public Speaking": 2, "Figma": 1},
                    {"london": 3, "austin": 2, "lisbon": 2}),
    "people":      ("People", 7, "Head of People", ["Recruiter", "People Partner"],
                    {"Recruiting": 6, "Compensation": 3, "Mentoring": 3, "Public Speaking": 1, "Compliance": 1},
                    {"berlin": 2, "bengaluru": 1, "lisbon": 1}),
    "finance":     ("Finance", 7, "Head of Finance", ["Financial Analyst", "Accountant"],
                    {"Financial Modeling": 6, "Forecasting": 5, "Compliance": 3, "SQL": 2, "Pricing": 1},
                    {"london": 2, "berlin": 2}),
}

PROJECTS = [  # key, label, summary, owner, required skills, status, start, end, budget USD, team size
    ("atlas", "Atlas", "Rebuild the billing platform on an event-sourced core.", "engineering",
     ["Go", "Kubernetes", "SQL", "Observability"], "Active", "2026-03-02", None, 1_200_000, 7),
    ("beacon", "Beacon", "Score customer health from product usage.", "data",
     ["Machine Learning", "Python", "dbt", "Account Management"], "Active", "2026-05-11", None, 450_000, 5),
    ("cobalt", "Cobalt", "Move every service onto the new Kubernetes platform.", "engineering",
     ["Kubernetes", "Terraform", "AWS", "Security"], "Completed", "2025-01-13", "2025-11-28", 800_000, 6),
    ("driftwood", "Driftwood", "Redesign the mobile app so it works offline.", "design",
     ["Mobile Development", "Interaction Design", "React", "Accessibility"], "Active", "2026-06-01", None,
     650_000, 6),
    ("ember", "Ember", "Draft answers to support tickets with an LLM assistant.", "data",
     ["LLM Engineering", "Python", "Knowledge Graphs", "UX Research"], "Active", "2026-08-17", None, 520_000, 5),
    ("fjord", "Fjord", "Replace the data warehouse with a lakehouse.", "data",
     ["Apache Spark", "Data Engineering", "AWS", "SQL"], "Completed", "2024-09-02", "2025-08-29", 900_000, 5),
    ("garnet", "Garnet", "Ship version 2 of the design system.", "design",
     ["Design Systems", "Figma", "CSS", "Accessibility"], "Completed", "2025-04-07", "2025-12-12", 300_000, 5),
    ("harbor", "Harbor", "Build a self-service portal for partners.", "product",
     ["TypeScript", "React", "Product Discovery", "Security"], "Planned", "2027-01-11", None, 700_000, 4),
    ("iris", "Iris", "Audit and fix accessibility across the product.", "design",
     ["Accessibility", "CSS", "UX Research"], "Active", "2026-09-07", None, 180_000, 4),
    ("juniper", "Juniper", "Open the German-speaking market with a local sales team.", "sales",
     ["Negotiation", "Market Research", "Account Management", "Pricing"], "Active", "2026-02-02", None,
     600_000, 5),
    ("kestrel", "Kestrel", "Test usage-based pricing with new customers.", "product",
     ["Pricing", "Statistics", "Market Research"], "Active", "2026-07-06", None, 150_000, 4),
    ("lumen", "Lumen", "Roll out tracing and alerting to every team.", "engineering",
     ["Observability", "Go", "Kubernetes"], "Completed", "2025-06-02", "2026-02-27", 350_000, 4),
    ("meridian", "Meridian", "Model the product catalogue as a knowledge graph.", "data",
     ["Knowledge Graphs", "Python", "Data Engineering", "Product Discovery"], "Planned", "2027-02-01", None,
     400_000, 4),
    ("nimbus", "Nimbus", "Cut cloud spend by a quarter.", "engineering",
     ["AWS", "Terraform", "Financial Modeling"], "Active", "2026-04-13", None, 120_000, 4),
    ("orchid", "Orchid", "Refresh the employer brand and the careers site.", "marketing",
     ["Brand Strategy", "Content Strategy", "Recruiting", "Figma"], "Completed", "2025-09-01", "2026-01-30",
     220_000, 5),
    ("pylon", "Pylon", "Forecast revenue every week instead of every quarter.", "finance",
     ["Forecasting", "Financial Modeling", "Statistics", "SQL"], "Active", "2026-05-04", None, 260_000, 4),
    ("quartz", "Quartz", "Pass a SOC 2 Type II audit.", "engineering",
     ["Security", "Compliance", "AWS"], "Active", "2026-01-12", None, 380_000, 5),
    ("ridge", "Ridge", "Redesign the first month for new hires.", "people",
     ["Recruiting", "Mentoring", "Content Strategy"], "Planned", "2027-01-04", None, 90_000, 4),
]

IC_LEVELS = {"Junior": 20, "Mid": 35, "Senior": 30, "Staff": 10, "Principal": 5}
HIRE_YEARS = {"Executive": (2014, 2014), "Director": (2014, 2019), "Manager": (2015, 2022),
              "Principal": (2014, 2020), "Staff": (2015, 2021), "Senior": (2016, 2024),
              "Mid": (2018, 2025), "Junior": (2023, 2026)}
# Faker sometimes produces a famous person's name; a fictional company shouldn't contain one.
RESERVED_NAMES = {"Tina Turner"}

LEVEL_RANK = {"Junior": 0, "Mid": 1, "Senior": 2, "Staff": 3, "Principal": 4, "Manager": 3, "Director": 5,
              "Executive": 6}


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")


def weighted(rng: random.Random, weights: dict):
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def weighted_sample(rng: random.Random, weights: dict, k: int) -> list:
    pool, picked = dict(weights), []
    for _ in range(min(k, len(pool))):
        choice = weighted(rng, pool)
        picked.append(choice)
        del pool[choice]
    return picked


class Company:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.fakers = {}
        for i, loc in enumerate(sorted({loc for *_, locs in OFFICES.values() for loc in locs})):
            fake = Faker(loc)
            fake.seed_instance(seed + i)
            self.fakers[loc] = fake
        self.people = []          # dicts
        self.used_names = set()
        self.skill_iri = {s: EX[f"skill_{slug(s)}"] for _, skills in SKILLS.values() for s in skills}

    def name_for(self, office: str) -> str:
        fake = self.fakers[weighted(self.rng, OFFICES[office][3])]
        while True:
            name = f"{fake.first_name()} {fake.last_name()}"
            if name in RESERVED_NAMES:
                continue
            if name not in self.used_names and slug(name) not in {p["slug"] for p in self.people}:
                self.used_names.add(name)
                return name

    def hire_date(self, level: str) -> date:
        lo, hi = HIRE_YEARS[level]
        start, end = date(lo, 1, 1), min(date(hi, 12, 31), date(2026, 10, 30))
        return start + timedelta(days=self.rng.randrange((end - start).days + 1))

    def add_person(self, dept, level, title, office, manager, skills, heads=None):
        name = self.name_for(office)
        experts = []
        if LEVEL_RANK[level] >= 2:
            experts = self.rng.sample(skills, k=min(len(skills), self.rng.choice([1, 1, 2])))
        elif level == "Mid" and self.rng.random() < 0.3:
            experts = [self.rng.choice(skills)]
        person = {"slug": slug(name), "name": name, "dept": dept, "level": level, "title": title,
                  "office": office, "manager": manager, "skills": skills, "experts": experts,
                  "hired": self.hire_date(level), "heads": heads, "projects": [], "leads": []}
        self.people.append(person)
        return person

    def skills_for(self, dept: str, level: str) -> list:
        pool = DEPARTMENTS[dept][4]
        count = self.rng.randint(2, 4) if level in ("Manager", "Director") else self.rng.randint(3, 6)
        skills = weighted_sample(self.rng, pool, count)
        if level in ("Manager", "Director"):
            skills += ["People Management", "Stakeholder Management"]
        elif level in ("Staff", "Principal") and self.rng.random() < 0.6:
            skills.append("Mentoring")
        if self.rng.random() < 0.15:  # a skill from another department
            other = self.rng.choice([d for d in DEPARTMENTS if d != dept])
            extra = weighted(self.rng, DEPARTMENTS[other][4])
            if extra not in skills:
                skills.append(extra)
        return skills

    def build_people(self):
        ceo = self.add_person("leadership", "Executive", "Chief Executive Officer", "berlin", None,
                              ["Stakeholder Management", "Public Speaking", "People Management", "Pricing"],
                              heads="leadership")
        self.add_person("leadership", "Director", "Chief of Staff", "berlin", ceo,
                        ["Stakeholder Management", "Roadmapping", "Financial Modeling"])
        for dept, (label, size, head_title, titles, pool, offices) in DEPARTMENTS.items():
            head = self.add_person(dept, "Director", head_title, weighted(self.rng, offices), ceo,
                                   self.skills_for(dept, "Director"), heads=dept)
            managers = []
            for _ in range(size // 9 if size > 12 else 0):
                managers.append(self.add_person(dept, "Manager", f"{label} Manager",
                                                weighted(self.rng, offices), head,
                                                self.skills_for(dept, "Manager")))
            for i in range(size - 1 - len(managers)):
                level = weighted(self.rng, IC_LEVELS)
                if level == "Principal" and dept not in ("engineering", "data", "design"):
                    level = "Staff"
                base = self.rng.choice(titles)
                title = base if level in ("Mid",) else f"{level} {base}"
                manager = managers[i % len(managers)] if managers else head
                self.add_person(dept, level, title, weighted(self.rng, offices), manager,
                                self.skills_for(dept, level))

    def staff_projects(self):
        # Directors sponsor work but don't staff it; nobody is on more than three projects.
        candidates = [p for p in self.people if p["level"] not in ("Executive", "Director")]
        lead_rank = {"Staff": 4, "Principal": 4, "Manager": 3, "Senior": 2, "Mid": 1, "Junior": 0}
        for key, _, _, owner, required, status, *_, team_size in PROJECTS:
            def score(p):
                overlap = len(set(p["skills"]) & set(required))
                return overlap * 3 + (2 if p["dept"] == owner else 0) - len(p["projects"]) * 2

            available = [p for p in candidates if len(p["projects"]) < 3]
            # The lead comes first: an experienced person, ideally from the owning department.
            experienced = [p for p in available if lead_rank[p["level"]] >= 2]
            lead = max([p for p in experienced if p["dept"] == owner] or experienced,
                       key=lambda p: lead_rank[p["level"]] + score(p) + self.rng.random() * 3)
            team = [lead]
            # Cover most required skills on purpose; leave the odd gap, as real staffing does.
            for skill in self.rng.sample(required, len(required)):
                if any(skill in p["skills"] for p in team) or self.rng.random() > 0.8:
                    continue
                holders = [p for p in available if skill in p["skills"] and p not in team]
                if holders:
                    team.append(max(holders, key=lambda p: score(p) + self.rng.random() * 3))
            ranked = sorted((p for p in available if p not in team),
                            key=lambda p: score(p) + self.rng.random() * 3, reverse=True)
            team += ranked[:max(0, team_size - len(team))]
            for p in team:
                p["projects"].append(key)
            lead["leads"].append(key)

    def graph(self) -> Graph:
        g = Graph()
        for prefix, ns in (("ex", EX), ("foaf", FOAF), ("org", ORG), ("rdfs", RDFS), ("xsd", XSD)):
            g.bind(prefix, ns)
        for key, (label, city, country, _) in OFFICES.items():
            o = EX[f"office_{key}"]
            g += [(o, RDF.type, EX.Office), (o, RDFS.label, Literal(label)),
                  (o, EX.city, Literal(city)), (o, EX.country, Literal(country))]
        for key, label in [("leadership", "Leadership")] + [(k, v[0]) for k, v in DEPARTMENTS.items()]:
            d = EX[f"department_{key}"]
            g += [(d, RDF.type, EX.Department), (d, RDFS.label, Literal(label))]
        for cat, (label, skills) in SKILLS.items():
            c = EX[f"category_{cat}"]
            g += [(c, RDF.type, EX.SkillCategory), (c, RDFS.label, Literal(label))]
            for s in skills:
                g += [(self.skill_iri[s], RDF.type, EX.Skill), (self.skill_iri[s], RDFS.label, Literal(s)),
                      (self.skill_iri[s], EX.inCategory, c)]
        for key, label, summary, owner, required, status, start, end, budget, _ in PROJECTS:
            p = EX[f"project_{key}"]
            g += [(p, RDF.type, EX.Project), (p, RDFS.label, Literal(label)), (p, EX.summary, Literal(summary)),
                  (p, EX.status, Literal(status)), (p, EX.startDate, Literal(start, datatype=XSD.date)),
                  (p, EX.budget, Literal(budget)), (p, EX.ownedBy, EX[f"department_{owner}"])]
            if end:
                g.add((p, EX.endDate, Literal(end, datatype=XSD.date)))
            g += [(p, EX.requiresSkill, self.skill_iri[s]) for s in required]
        for person in self.people:
            e = EX[f"employee_{person['slug']}"]
            g += [(e, RDF.type, EX.Employee), (e, FOAF.name, Literal(person["name"])),
                  (e, EX.jobTitle, Literal(person["title"])), (e, EX.level, Literal(person["level"])),
                  (e, EX.hireDate, Literal(person["hired"].isoformat(), datatype=XSD.date)),
                  (e, ORG.memberOf, EX[f"department_{person['dept']}"]),
                  (e, ORG.basedAt, EX[f"office_{person['office']}"])]
            if person["manager"]:
                g.add((e, ORG.reportsTo, EX[f"employee_{person['manager']['slug']}"]))
            if person["heads"]:
                g.add((e, ORG.headOf, EX[f"department_{person['heads']}"]))
            g += [(e, EX.hasSkill, self.skill_iri[s]) for s in person["skills"]]
            g += [(e, EX.expertIn, self.skill_iri[s]) for s in person["experts"]]
            g += [(e, EX.worksOn, EX[f"project_{k}"]) for k in person["projects"]]
            g += [(e, EX.leads, EX[f"project_{k}"]) for k in person["leads"]]
        return g


HEADER = """# Acme: a fictional software company, as RDF.
# Generated by scripts/generate_data.py (seed {seed}). Do not edit by hand:
# change the script and run it again. All people and organisations are fictional.

"""


def render(seed: int = SEED) -> str:
    company = Company(seed)
    company.build_people()
    company.staff_projects()
    return HEADER.format(seed=seed) + company.graph().serialize(format="turtle")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if data/company.ttl is out of date")
    args = parser.parse_args()
    text = render()
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print("data/company.ttl is out of date: run python scripts/generate_data.py", file=sys.stderr)
            return 1
        print("data/company.ttl is up to date.")
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"Wrote {OUT.relative_to(Path.cwd()) if OUT.is_relative_to(Path.cwd()) else OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
