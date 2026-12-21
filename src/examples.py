# src/examples.py
"""Example queries: the showcase questions on Overview and the library on the Query page."""
from dataclasses import dataclass

PEOPLE_QUERY = """SELECT ?name ?title ?department ?office WHERE {
  ?person a ex:Employee ;
          foaf:name ?name ;
          ex:jobTitle ?title ;
          org:memberOf/rdfs:label ?department ;
          org:basedAt/ex:city ?office .
}
ORDER BY ?department ?name
"""


@dataclass(frozen=True)
class Question:
    key: str
    question: str
    why: str          # what makes this a graph question, in plain words (HTML allowed: <code>)
    query: str


QUESTIONS = [
    Question(
        "gaps",
        "Which projects are missing a skill, and who could fill the gap?",
        "Finds skills a project needs that nobody on its team has (<code>FILTER NOT EXISTS</code>), "
        "then looks for experts anywhere else in the company.",
        """SELECT ?project ?missing ?expert ?title WHERE {
  ?p a ex:Project ;
     rdfs:label ?project ;
     ex:status ?status ;
     ex:requiresSkill ?skill .
  FILTER(?status != "Completed")
  ?skill rdfs:label ?missing .
  FILTER NOT EXISTS { ?member ex:worksOn ?p ; ex:hasSkill ?skill }
  OPTIONAL { ?e ex:expertIn ?skill ; foaf:name ?expert ; ex:jobTitle ?title . }
}
ORDER BY ?project ?expert
"""),
    Question(
        "rare",
        "Which skills does only a handful of people have?",
        "Counts the people behind each skill and keeps the rare ones (<code>GROUP BY</code> with "
        "<code>HAVING</code>). If these people leave, the skill leaves with them.",
        """SELECT ?skill (COUNT(?person) AS ?people)
       (GROUP_CONCAT(?name; separator=", ") AS ?who) WHERE {
  ?s a ex:Skill ; rdfs:label ?skill .
  ?person ex:hasSkill ?s ; foaf:name ?name .
}
GROUP BY ?skill
HAVING (COUNT(?person) <= 3)
ORDER BY ?people ?skill
"""),
    Question(
        "rollup",
        "How many people roll up to each leader?",
        "<code>org:reportsTo+</code> follows the reporting line through every level, so a single "
        "pattern counts a whole organisation, however deep it goes.",
        """SELECT ?leader ?department (COUNT(DISTINCT ?person) AS ?people) WHERE {
  ?head org:headOf ?d ; foaf:name ?leader .
  ?d rdfs:label ?department .
  ?person org:reportsTo+ ?head .
}
GROUP BY ?leader ?department
ORDER BY DESC(?people)
"""),
    Question(
        "together",
        "Which departments work together most?",
        "Walks from people to the projects they share and back to their departments, then counts "
        "the shared projects for each pair of departments.",
        """SELECT ?first ?second (COUNT(DISTINCT ?project) AS ?sharedProjects) WHERE {
  ?a ex:worksOn ?project ; org:memberOf/rdfs:label ?first .
  ?b ex:worksOn ?project ; org:memberOf/rdfs:label ?second .
  FILTER(STR(?first) < STR(?second))
}
GROUP BY ?first ?second
ORDER BY DESC(?sharedProjects) ?first
LIMIT 8
"""),
]

EXAMPLES: dict[str, dict[str, str]] = {
    "Look things up": {
        "Everyone, with department and office": PEOPLE_QUERY,
        "Who in Lisbon knows React?": """SELECT ?name ?title WHERE {
  ?person a ex:Employee ;
          foaf:name ?name ;
          ex:jobTitle ?title ;
          org:basedAt/ex:city "Lisbon" ;
          ex:hasSkill/rdfs:label "React" .
}
ORDER BY ?name
""",
        "People hired since 2025": """SELECT ?name ?title ?hired WHERE {
  ?person ex:hireDate ?hired ;
          foaf:name ?name ;
          ex:jobTitle ?title .
  FILTER(?hired >= "2025-01-01"^^xsd:date)
}
ORDER BY DESC(?hired)
""",
        "Projects with their leads": """SELECT ?project ?status ?lead ?budget WHERE {
  ?p a ex:Project ;
     rdfs:label ?project ;
     ex:status ?status ;
     ex:budget ?budget .
  ?leader ex:leads ?p ; foaf:name ?lead .
}
ORDER BY ?status DESC(?budget)
""",
    },
    "Follow links": {
        "Karla Hamilton's chain of managers": """SELECT ?manager ?title WHERE {
  ?employee foaf:name "Karla Hamilton" ;
       org:reportsTo+ ?m .
  ?m foaf:name ?manager ;
     ex:jobTitle ?title .
}
""",
        "Who works with Carmen Harris?": """SELECT DISTINCT ?colleague ?project WHERE {
  ?hanno foaf:name "Carmen Harris" ;
         ex:worksOn ?p .
  ?other ex:worksOn ?p ;
         foaf:name ?colleague .
  ?p rdfs:label ?project .
  FILTER(?other != ?hanno)
}
ORDER BY ?project ?colleague
""",
        "Skills each project needs but its team lacks": QUESTIONS[0].query,
    },
    "Count and compare": {
        "Headcount and project budget by department": """SELECT ?department ?people ?projectBudget WHERE {
  ?d a ex:Department ; rdfs:label ?department .
  { SELECT ?d (COUNT(?person) AS ?people) WHERE { ?person org:memberOf ?d } GROUP BY ?d }
  OPTIONAL { SELECT ?d (SUM(?budget) AS ?projectBudget)
             WHERE { ?p ex:ownedBy ?d ; ex:budget ?budget } GROUP BY ?d }
}
ORDER BY DESC(?people)
""",
        "Rare skills": QUESTIONS[1].query,
        "People per leader": QUESTIONS[2].query,
    },
    "Yes or no, and new graphs": {
        "Does anyone in Austin know Rust?": """ASK {
  ?person org:basedAt/ex:city "Austin" ;
          ex:hasSkill/rdfs:label "Rust" .
}
""",
        "Who collaborates with whom (CONSTRUCT)": """CONSTRUCT { ?a ex:collaboratesWith ?b . } WHERE {
  ?a ex:worksOn ?project .
  ?b ex:worksOn ?project .
  FILTER(STR(?a) < STR(?b))
}
""",
        "Everything about the Atlas project": "DESCRIBE ex:project_atlas\n",
    },
    "Change the data": {
        "Hire someone": """INSERT DATA {
  ex:employee_mira_patel a ex:Employee ;
      foaf:name "Mira Patel" ;
      ex:jobTitle "Data Scientist" ;
      ex:level "Mid" ;
      ex:hireDate "2026-12-18"^^xsd:date ;
      org:memberOf ex:department_data ;
      org:basedAt ex:office_lisbon ;
      org:reportsTo ex:employee_melissa_reeves ;
      ex:hasSkill ex:skill_python, ex:skill_statistics ;
      ex:worksOn ex:project_beacon .
}
""",
        "Move Karla Hamilton to Lisbon": """DELETE { ?employee org:basedAt ?old }
INSERT { ?employee org:basedAt ex:office_lisbon }
WHERE {
  ?employee foaf:name "Karla Hamilton" ;
       org:basedAt ?old .
}
""",
        "Mark Atlas as completed": """DELETE { ex:project_atlas ex:status ?old }
INSERT { ex:project_atlas ex:status "Completed" ;
                       ex:endDate "2026-12-18"^^xsd:date }
WHERE { ex:project_atlas ex:status ?old }
""",
        "Remove Mira Patel again": """DELETE WHERE { ex:employee_mira_patel ?p ?o } ;
DELETE WHERE { ?s ?p ex:employee_mira_patel }
""",
    },
}
