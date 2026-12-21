# Acme: a knowledge graph you can explore and query

A Streamlit app for exploring a **knowledge graph** of a fictional software company, Acme, which has 117 people, 18 projects, 44 skills, 9 departments and 5 offices. You can follow the links between them, ask questions in **SPARQL** (or in plain English), and change the data safely.

The **Learn** page explains how it all works, step by step, using the project's own files: how the ontology was designed, how the knowledge graph is built from RDF triples, how SPARQL queries it, and how a language model writes SPARQL once it is given the graph's schema.

The data is static: it was generated once from a fixed seed and is stored in this repository as Turtle, so every visitor sees the same company. No live data and no external services are needed. Plain-English queries are optional and need an OpenAI API key, which each user brings.

![Overview](docs/overview.png)

## What's inside

| Page | What it shows |
|---|---|
| **Overview** | One fact from the graph, set large, and the size of the company. Four questions that only a graph answers well, each answered live: skill gaps on projects and who could fill them, skills held by three people or fewer, how many people roll up to each leader, and which departments share projects. Each has *Open in editor* to see the SPARQL behind it. |
| **Explore** | Pick any person, project, skill, department or office. The left side lists everything it links to, and each link is a button you can follow. The right side draws its neighbourhood, one or two links out. *The whole company* shows everyone at once. The focused item is kept in the URL, so you can share a link to it. |
| **Query** | A SPARQL editor with 17 examples grouped by what they teach. Read queries run as you type. Updates run when you click **Run update**, and anything that removes data asks you to confirm first. *Restore original data* undoes your changes. |
| **Schema** | A diagram of the classes and links, the prefixes, the source files to download, and a table of properties for each class, generated from the SHACL shapes. |
| **Learn** | A four-chapter walkthrough of how the project is built (see below). |

Each kind of thing has its own shape and colour everywhere in the app: people ● blue, projects ◆ orange, skills ▲ green, departments ⬢ light grey and offices ■ grey. The colours were checked for colour-blind separation, and the shapes repeat the information, so colour is never the only clue.

| Explore | Query |
|---|---|
| ![Explore](docs/explore.png) | ![Query](docs/query.png) |

| Confirming an update that removes data | Schema |
|---|---|
| ![Confirm](docs/confirm-delete.png) | ![Schema](docs/schema.png) |

## The Learn page

The Learn page teaches the whole pipeline in four chapters. Each chapter pairs a short explanation with a live example taken from the project's real files, so the page always matches the code.

1. **Design the ontology.** Start from the questions the graph must answer, reuse FOAF and the W3C Organization ontology, then define classes and properties. The definitions are quoted from `data/ontology.ttl`. The chapter then adds rules with SHACL, and you can check a new employee record against the shapes and read the problems in plain English.
2. **Build the graph with RDF.** It covers triples, IRIs and typed literals, how Turtle writes them, and the loop in `scripts/generate_data.py` that writes each person. You can pick any thing in the graph to see it as Turtle, as triples and as a diagram.
3. **Ask with SPARQL.** Queries are triple patterns. A chart shows a query narrowing down as each pattern is added (117 → 23 → 2 people). The chapter also covers property paths (`org:reportsTo+`) and the different query forms.
4. **Let an LLM write SPARQL.** It shows why grounding matters, by running a plausible but ungrounded query next to a grounded one on the live graph. Then it follows one question through each step:
   * the schema text built from the shapes, the ontology and the data
   * the exact prompt, with a token and cost estimate
   * the model's reply
   * extraction of the query from the reply
   * checks, including a list of any term that doesn't exist in the graph
   * the results

   Example questions come with example replies, clearly labelled, so the chapter works without an API key. With a key, *Send* gets the model's own reply.

![Learn](docs/learn.png)

## The data

| File | Contents |
|---|---|
| `data/company.ttl` | The graph: 2,077 triples. |
| `data/ontology.ttl` | Classes and properties with labels and comments. It reuses [FOAF](http://xmlns.com/foaf/0.1/) for people and the W3C [Organization ontology](https://www.w3.org/TR/vocab-org/) for `org:memberOf`, `org:headOf`, `org:reportsTo` and `org:basedAt`. |
| `data/shapes.ttl` | SHACL shapes: what each class must have. The tests check the data against them. |

The ontology's classes are `ex:Employee` (a `foaf:Person`), `ex:Project`, `ex:Skill`, `ex:SkillCategory`, `ex:Department` (an `org:OrganizationalUnit`) and `ex:Office` (an `org:Site`). People have a title, level and hire date. They report to a manager, belong to a department, work from an office, have skills (`ex:hasSkill`, with `ex:expertIn` for experts) and work on projects (`ex:worksOn`, with `ex:leads` for the lead). Projects have a status, dates, a budget, an owning department and required skills.

IRIs are readable, for example `ex:employee_karla_hamilton`, `ex:project_atlas`, `ex:skill_rust`, `ex:department_engineering` and `ex:office_lisbon`.

The data was generated to contain real findings: three projects lack a skill they need, a few skills are held by only two or three people, and reporting lines run up to four levels deep. To regenerate it, for example after changing the generator:

```bash
pip install -r requirements-dev.txt
python scripts/generate_data.py           # writes data/company.ttl
python scripts/generate_data.py --check   # fails if the file is out of date
```

## Run it

Requires **Python 3.10+**.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run src/app.py
```

Streamlit prints the URL, usually http://localhost:8501.

> On Debian/Ubuntu, if creating the venv fails with *"ensurepip is not available"*, run `sudo apt install python3-venv` (or `python3.10-venv`) and try again.

### Plain-English questions (optional)

Only **Write the query** on the Query page needs an OpenAI API key. Everything else works without one.

* **Normal use:** each user pastes their own key under **API key** on the Query page. It is kept only in that browser session, and it is never saved, logged or shown.
* **Local development:** copy `.env.example` to `.env` and fill in `OPENAI_API_KEY`. The app uses it when no key is typed in. `.env` is git-ignored; never commit it, and never deploy with it.
* `OPENAI_MODEL` selects another chat model (the default is `gpt-4o-mini`).
* The same key box is on the Learn page, where **Send** runs a single question through the pipeline.

The prompt includes the schema and the names of the projects, skills, departments and offices, so the model uses the real vocabulary. A question with `gpt-4o-mini` costs about **$0.00025**: about 1,300 input tokens plus a short answer. Length caps (300 characters in, 400 tokens out) keep the worst case under $0.0005. A written query goes into the editor for you to read. If it would change the data, it waits for you to run it.

### Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The 85 tests cover these areas:

* The SPARQL guard rails.
* The data, checked against its SHACL shapes and against a fresh run of the generator.
* The diagrams.
* Every page, driven headlessly: following links, running every example, confirming and cancelling deletions, and restoring data.
* The Learn page: every chapter, the record check, and the LLM pipeline with a fake model in place of OpenAI.

The tests never call the OpenAI API. They use a fake client and ignore any key in `.env`.

## Safety

* Queries are classified by rdflib's SPARQL parser, so `PREFIX` lines, comments, `ASK` and `DESCRIBE` all work.
* `LOAD`, `SERVICE`, `FROM`, `USING`, `CLEAR`, `DROP`, `CREATE`, `ADD`, `MOVE` and `COPY` are rejected, because they could read local files or URLs or wipe the graph.
* Updates that remove data (`DELETE DATA`, `DELETE WHERE`, `DELETE … INSERT … WHERE`) need a second click to confirm. Editing the query cancels a pending confirmation.
* Each browser session gets its own copy of the graph, so one visitor's changes never affect another.
* Diagrams are self-contained, with vis-network inlined, and they work offline. Names are escaped, so an inserted name like `</script>` stays text.

## Project structure

```
├─ data/                   company.ttl, ontology.ttl, shapes.ttl
├─ scripts/generate_data.py  deterministic generator for company.ttl (Faker, fixed seed)
├─ src/
│  ├─ app.py               entry point: page setup and top navigation
│  ├─ views/               overview.py, explore.py, query.py, schema_page.py, learn.py
│  ├─ kg.py                loads the graph; kinds of thing, with their shapes and colours
│  ├─ schema.py            reads the SHACL shapes for the Schema page and the prompt
│  ├─ sparql_service.py    parses, classifies, guards and runs SPARQL
│  ├─ nl2sparql.py         plain English to SPARQL (OpenAI, bring your own key)
│  ├─ visualizer.py        network diagrams (vis-network)
│  ├─ examples.py          showcase questions and the example library
│  ├─ teach.py             Learn page helpers: file excerpts, record checks, example replies
│  ├─ apikey.py            the shared bring-your-own-key box
│  ├─ charts.py            ranked bar charts
│  ├─ state.py             per-session graph and cached results
│  ├─ ui.py, styles.css    shared HTML pieces and styles
│  ├─ assets/              vis-network.min.js
│  └─ static/              IBM Plex fonts, logo
├─ .streamlit/config.toml  theme (colours, fonts) and static file serving
├─ tests/
└─ docs/                   screenshots
```

## Credits

* [rdflib](https://rdflib.readthedocs.io/) (BSD) for the graph and SPARQL. [pySHACL](https://github.com/RDFLib/pySHACL) (Apache 2.0) for validation. [Streamlit](https://streamlit.io/) (Apache 2.0) for the interface. [Altair](https://altair-viz.github.io/) (BSD) for the charts.
* [vis-network](https://visjs.github.io/vis-network/) 9.1.2, dual licensed under Apache 2.0 and MIT, is included in `src/assets/` with its licence header.
* [IBM Plex](https://github.com/IBM/plex) fonts, under the SIL Open Font License; see `src/static/fonts/OFL.txt`.
* Names were generated with [Faker](https://faker.readthedocs.io/). Acme and everyone in it are fictional.
