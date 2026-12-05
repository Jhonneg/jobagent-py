"""ATS keyword matching (ats.py) and the CV layout that uses it. No LLM, no network."""

from helpers import make_job

from jobagent import ats
from jobagent.apply import draft_application, render_cv_html, select_for_job

POSTING = """Requisitos: NodeJS, TypeScript, APIs RESTful, Postgres, Docker, Git, CI/CD e testes unitários.
Desejável: Java, Kubernetes, AWS, Scrum, inglês intermediário. Boa comunicação e proatividade."""


def backend_job():  # noqa: ANN201
    return make_job(
        title="Desenvolvedor Back-end Júnior", body=POSTING, extracted={"stack": ["node.js", "java"]}
    )


def test_find_keeps_the_postings_spelling_and_respects_word_boundaries():
    found = ats.find("Vaga: NodeJS, Postgres e APIs REST. Comunicação!")
    assert found["Node.js"] == "NodeJS"
    assert found["PostgreSQL"] == "Postgres"
    assert found["REST"] == "APIs REST"
    assert found["Comunicação"] == "Comunicação"  # accents are kept in the spelling, ignored in matching

    words = set(ats.find("JavaScript, GitHub, PostgreSQL, Node.js, react native"))
    assert "Java" not in words  # inside "JavaScript"
    assert "Git" not in words  # inside "GitHub"
    assert "SQL" not in words  # inside "PostgreSQL"
    assert "React" not in words  # "React Native" is its own keyword
    assert {"JavaScript", "GitHub", "PostgreSQL", "Node.js", "React Native"} <= words
    assert list(ats.find("python python Python")) == ["Python"]
    assert ats.find("nodejs e depois NodeJS")["Node.js"] == "NodeJS"  # a capitalised spelling wins
    assert ats.find("fastapi, postgresql")["FastAPI"] == "FastAPI"  # lowercase-only: our capitals


def test_respell_only_swaps_items_that_are_exactly_the_keyword():
    terms = {"Node.js": "NodeJS", "AWS": "AWS", "Proatividade": "proatividade"}
    assert ats.respell("Node.js", terms) == "NodeJS"
    assert ats.respell("AWS EC2", terms) == "AWS EC2"  # says more than the keyword: kept
    assert ats.respell("Pro-ativo", terms) == "Proatividade"  # capital kept for a list of capitals
    assert ats.respell("Docker", terms) == "Docker"  # not asked for: unchanged


def test_report_says_what_is_on_the_cv_in_his_facts_or_missing(master):
    app = draft_application(master, backend_job(), None)
    status = {k.keyword: k.status for k in app.selection.keywords}
    assert status["Node.js"] == status["PostgreSQL"] == status["Comunicação"] == "on_cv"
    assert status["Java"] == status["Kubernetes"] == status["Agile"] == "missing"
    terms = {k.keyword: k.term for k in app.selection.keywords}
    assert terms["Node.js"] == "NodeJS" and terms["Agile"] == "Scrum"  # reported in the posting's words


def test_a_keyword_he_lacks_never_reaches_the_cv_or_the_cover_prompt(master):
    job = backend_job()
    selection = select_for_job(master, job)
    assert "Java" not in selection.posting_terms and "Kubernetes" not in selection.posting_terms
    cv = ats.visible_text(render_cv_html(master, selection))
    assert "Java " not in cv.replace("JavaScript", "") and "Kubernetes" not in cv and "Scrum" not in cv
    assert "NodeJS" in cv and "Postgres," in cv  # his skills, in the posting's words


def test_a_keyword_in_his_facts_but_not_on_this_cv_is_reported_as_such(master):
    # Pong (WebSockets) is not among the three projects chosen for a Python job, but it is in his facts.
    job = make_job(title="Dev Python", body="Python, LangChain, OpenAI e WebSockets", extracted={"stack": []})
    app = draft_application(master, job, None)
    assert "pong" not in app.selection.project_ids
    assert {k.keyword: k.status for k in app.selection.keywords}["WebSockets"] == "in_facts"


def test_cv_follows_his_layout(master):
    html = render_cv_html(master, select_for_job(master, backend_job()))
    text = ats.visible_text(html)
    order = ["Experiência", "Projetos Pessoais", "Formação", "Línguas", "Habilidades"]
    assert [text.index(h) for h in order] == sorted(text.index(h) for h in order)
    assert "Perfil" not in text  # no summary section (he asked)
    assert "Pintor" not in text  # showOnCv: false
    assert all(b in text for b in master.experience[0].bullets)
    assert "Soft Skills" in text and "LinkedIn: https://" in text
    chosen = next(p for p in master.projects if p.name in text)
    assert all(b in text for b in chosen.bullets)  # every bullet, as on his PDF
