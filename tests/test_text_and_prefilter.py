from helpers import posting

from jobagent.prefilter import is_dev_title, is_senior_title, label_hints, prefilter, title_tag
from jobagent.text import escape_html, norm, norm_stack, strip_html


def test_stack_aliases_and_html_escaping():
    assert norm_stack("NodeJS") == "node.js"
    assert norm_stack("Postgres") == "postgresql"
    assert norm("  Híbrido\n  SÃO Paulo ") == "hibrido sao paulo"
    assert escape_html('<b>"x"&\'') == "&lt;b&gt;&quot;x&quot;&amp;&#39;"


def test_strip_html_decodes_escaped_html_and_drops_tags():
    escaped = "&lt;p&gt;Ol&lt;b&gt;&aacute;&lt;/b&gt;&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Node &amp;amp; React&lt;/li&gt;&lt;/ul&gt;"
    assert " ".join(strip_html(escaped).split()) == "Ol &aacute; Node & React"
    assert strip_html("<b>bold</b> text") == "bold text"
    assert "<" not in strip_html("<p>Hi</p><script>alert(1)</script>")


def test_label_hints_and_title_tags():
    assert label_hints(["Híbrido", "Júnior"]).mode == "hybrid"
    assert label_hints(["Sênior"]).has_senior is True
    # react-brasil/vagas puts emojis in front of its labels
    emoji = label_hints(["🏢 Remoto", "🧑 Júnior", "⚖️ PJ"])
    assert (emoji.mode, emoji.has_junior) == ("remote", True)
    assert label_hints(["👴 Senior"]).has_senior is True
    tag = title_tag("[Híbrido / São Paulo, Brasil] Dev")
    assert (tag.mode, tag.city_candidates) == ("hybrid", ["São Paulo"])
    assert title_tag("[Joinville/SC] Dev").city_candidates == ["Joinville"]
    empty = title_tag("Dev sem tag")
    assert (empty.mode, empty.city_candidates) == (None, [])


def test_prefilter_rejects_senior_only_but_keeps_senior_plus_junior_and_plain():
    assert prefilter(posting(labels=["Sênior"]))
    assert prefilter(posting(labels=["Sênior", "Júnior"])) is None
    assert prefilter(posting(labels=[])) is None
    assert prefilter(posting(labels=["Stale"]))


def test_title_checks_dev_vs_non_dev_and_senior_vs_junior():
    assert is_dev_title("Desenvolvedor(a) Backend Júnior")
    assert is_dev_title("Software Engineer")
    assert is_dev_title("Estágio em Desenvolvimento de Software")
    # seen live on backend-br/vagas: "full-stack" with a hyphen was skipped as non-dev
    assert is_dev_title("[Remoto] Full-stack Engineer React.js • UX Design • Node.js (Strider)")
    assert is_dev_title("Full Stack Engineer")
    assert is_dev_title("Fullstack Developer")
    # trainee programs: kept when they name a tech area, skipped when they don't
    for title in (
        "Programa Trainee Tech 2027",
        "Trainee de Tecnologia",
        "Tech Trainee",
        "Trainee TI",
        "Trainee em Dados",
    ):
        assert is_dev_title(title), title
        assert not is_senior_title(title), title
    assert not is_dev_title("Trainee Comercial")
    assert not is_dev_title("Analista de Marketing")
    assert not is_dev_title("Motorista")
    assert is_senior_title("Desenvolvedor Sênior")
    assert is_senior_title("Software Engineer III")
    assert is_senior_title("Tech Lead Backend")
    assert not is_senior_title("Desenvolvedor Júnior")
    assert not is_senior_title("Desenvolvedor Jr/Pleno")
    assert not is_senior_title("Desenvolvedor Backend")
