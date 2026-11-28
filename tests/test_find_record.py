"""Candidate records for a title, from the four registries."""

import io
import json
import sys
import urllib.parse
from collections.abc import Sequence

import find_record
import pytest
from find_record import main
from verify import RegistryUnavailableError

TITLE = "Simulating physics with computers"
CROSSREF = "api.crossref.org"
OPENALEX = "api.openalex.org"
ARXIV = "export.arxiv.org"
BOOK_SEARCH = "openlibrary.org/search.json"
EDITIONS = "/editions.json"

type Route = bytes | Exception | None


def crossref(*works: dict[str, object]) -> bytes:
    return json.dumps({"message": {"items": list(works)}}).encode()


def paper(**changes: object) -> dict[str, object]:
    work: dict[str, object] = {
        "DOI": "10.1007/BF02650179",
        "title": [TITLE],
        "author": [{"family": "Feynman", "given": "Richard P."}],
        "issued": {"date-parts": [[1982, 6]]},
        "container-title": ["International Journal of Theoretical Physics"],
        "volume": "21",
        "page": "467-488",
    }
    work.update(changes)
    return work


def openalex(*works: object) -> bytes:
    return json.dumps({"results": list(works)}).encode()


def alex_work(**changes: object) -> dict[str, object]:
    work: dict[str, object] = {
        "id": "https://openalex.org/W1",
        "doi": "https://doi.org/10.1007/bf02650179",
        "title": TITLE,
        "publication_year": 1982,
        "authorships": [{"author": {"display_name": "Richard P. Feynman"}}],
        "primary_location": {"source": {"display_name": "Int J Theor Phys"}},
    }
    work.update(changes)
    return work


def feed(*entries: str) -> bytes:
    return (
        '<feed xmlns:arxiv="http://arxiv.org/schemas/atom" '
        f'xmlns="http://www.w3.org/2005/Atom">{"".join(entries)}</feed>'
    ).encode()


def preprint(number: str, title: str, journal: str = "") -> str:
    return f"""<entry>
    <id>http://arxiv.org/abs/{number}v3</id>
    <published>2017-06-12T17:57:34Z</published>
    <title>{title}</title>
    <author><name>Ashish Vaswani</name></author>
    <arxiv:journal_ref>{journal}</arxiv:journal_ref>
  </entry>"""


def books(*works: object) -> bytes:
    return json.dumps({"docs": list(works)}).encode()


def book(number: int = 1, /, **changes: object) -> dict[str, object]:
    work: dict[str, object] = {
        "key": f"/works/OL{number}W",
        "title": "Optics",
        "author_name": ["Eugene Hecht"],
        "first_publish_year": 1974,
        "edition_count": 4,
    }
    work.update(changes)
    return work


def editions(*items: object) -> bytes:
    return json.dumps({"entries": list(items)}).encode()


def isbn_13(number: int) -> str:
    """A valid ISBN-13 that ends in `number` and its check digit."""
    body = f"978{number:09}"
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return f"{body}{-total % 10}"


def edition(number: int, published: str, /, **changes: object) -> dict[str, object]:
    item: dict[str, object] = {
        "title": "Optics",
        "isbn_13": [isbn_13(number)],
        "publish_date": published,
        "publishers": ["Pearson"],
    }
    item.update(changes)
    return item


class FakeRegistries:
    """Answers each registry's address, with no hits unless a route says otherwise."""

    def __init__(self, **routes: Route) -> None:
        self.routes: list[tuple[str, Route]] = [
            (EDITIONS, routes.get("editions", editions())),
            (CROSSREF, routes.get("crossref", crossref())),
            (OPENALEX, routes.get("openalex", openalex())),
            (ARXIV, routes.get("arxiv", feed())),
            (BOOK_SEARCH, routes.get("books", books())),
        ]
        self.requested: list[str] = []

    def __call__(self, url: str) -> bytes | None:
        self.requested.append(url)
        answer = next(route for part, route in self.routes if part in url)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def asked(self, part: str) -> dict[str, str]:
        (url,) = (url for url in self.requested if part in url)
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


class Run:
    def __init__(self, code: int, out: str, err: str) -> None:
        self.code = code
        self.err = err
        self.lines = out.splitlines()
        self.candidates = [line.split(" | ") for line in self.lines if " | " in line]

    @property
    def labels(self) -> list[str]:
        return [cells[0] for cells in self.candidates]


@pytest.fixture
def run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> "Runner":
    return Runner(monkeypatch, capsys)


class Runner:
    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.monkeypatch = monkeypatch
        self.capsys = capsys

    def __call__(
        self, argv: Sequence[str], registries: FakeRegistries | None = None
    ) -> Run:
        fake = registries or FakeRegistries()
        self.monkeypatch.setattr(find_record, "RegistryClient", lambda: fake)
        code = main(argv)
        captured = self.capsys.readouterr()
        return Run(code, captured.out, captured.err)


# What is asked


def test_each_registry_is_asked_once_for_the_title_and_author(run: Runner) -> None:
    registries = FakeRegistries()

    run(["Simulating: physics, with | computers?", "--author", "Feynman"], registries)

    assert len(registries.requested) == 4
    words = "simulating physics with computers"
    assert registries.asked(CROSSREF)["query.author"] == "Feynman"
    assert registries.asked(OPENALEX)["filter"] == f"title.search:{words}"
    assert registries.asked(ARXIV)["search_query"] == f'ti:"{words}" AND au:"feynman"'
    assert registries.asked(BOOK_SEARCH)["q"] == words
    assert registries.asked(BOOK_SEARCH)["author"] == "feynman"


def test_without_an_author_no_search_is_narrowed(run: Runner) -> None:
    registries = FakeRegistries()

    run([TITLE], registries)

    assert "query.author" not in registries.asked(CROSSREF)
    assert "au:" not in registries.asked(ARXIV)["search_query"]
    assert "author" not in registries.asked(BOOK_SEARCH)


@pytest.mark.parametrize(
    ("argv", "problem"),
    [
        (["x" * 301], "title of at most 300 characters, got 301"),
        ([""], "title with words in it"),
        (["?!"], "title with words in it"),
        ([TITLE, "--author", "x" * 101], "author of at most 100 characters"),
        ([TITLE, "--author", " "], "author with words in it"),
        ([TITLE, "--year", "82"], "year from 1600, got 82"),
    ],
)
def test_bad_arguments_exit_2_before_any_request(
    run: Runner, argv: list[str], problem: str
) -> None:
    registries = FakeRegistries()
    result = run(argv, registries)
    assert result.code == 2
    assert problem in result.err
    assert registries.requested == []


def test_longest_title_is_accepted(run: Runner) -> None:
    assert run(["x" * 300]).code == 0


# What is listed


def test_no_match_anywhere_says_so_and_exits_0(run: Runner) -> None:
    result = run([TITLE])
    assert result.code == 0
    assert result.lines == [
        "4 of 4 registries answered; 0 candidates, each to be checked with verify.py."
    ]


def test_paper_two_registries_hold_is_listed_once_from_the_registrant(
    run: Runner,
) -> None:
    registries = FakeRegistries(
        crossref=crossref(paper()), openalex=openalex(alex_work())
    )
    assert run([TITLE], registries).lines[1:] == [
        "doi:10.1007/bf02650179 | 1982 | Simulating physics with computers | Feynman"
        " | International Journal of Theoretical Physics, vol 21, p 467"
        " | Crossref, OpenAlex | title matches"
    ]


def test_second_record_fills_what_the_first_lacks(run: Runner) -> None:
    bare: dict[str, object] = {
        "DOI": "10.1007/BF02650179",
        "title": ["Simulating physics"],
    }
    registries = FakeRegistries(crossref=crossref(bare), openalex=openalex(alex_work()))
    assert run([TITLE], registries).candidates == [
        [
            "doi:10.1007/bf02650179",
            "1982",
            "Simulating physics",
            "Richard P. Feynman",
            "Int J Theor Phys",
            "Crossref, OpenAlex",
            "title matches",
        ]
    ]


def test_matching_titles_come_before_higher_ranked_others(run: Runner) -> None:
    reprint = paper(DOI="10.1201/1", issued={"date-parts": [[None]]})
    other = paper(DOI="10.1063/2", title=["Quantum mechanical computers"])
    registries = FakeRegistries(crossref=crossref(other, reprint, paper()))

    result = run(["SIMULATING PHYSICS WITH COMPUTERS"], registries)

    assert [(cells[0], cells[1], cells[-1]) for cells in result.candidates] == [
        ("doi:10.1201/1", "no year", "title matches"),
        ("doi:10.1007/bf02650179", "1982", "title matches"),
        ("doi:10.1063/2", "1982", "title differs"),
    ]


def test_crossref_work_matches_with_its_subtitle(run: Runner) -> None:
    work = paper(title=["Probability"], subtitle=["The logic"])
    result = run(["Probability: the logic"], FakeRegistries(crossref=crossref(work)))
    assert result.candidates[0][2] == "Probability The logic"
    assert result.candidates[0][-1] == "title matches"


def test_arxiv_paper_and_its_openalex_record_are_one_candidate(run: Runner) -> None:
    title = "Attention Is All You Need"
    registries = FakeRegistries(
        arxiv=feed(
            preprint("1706.03762", title),
            preprint("2104.04692", f"Not All {title}", journal="ACL 2021"),
        ),
        openalex=openalex(
            alex_work(doi="https://doi.org/10.48550/arxiv.1706.03762", title=title)
        ),
    )
    assert run([title], registries).candidates == [
        [
            "arXiv:1706.03762",
            "1982",
            title,
            "Richard P. Feynman",
            "Int J Theor Phys",
            "OpenAlex, arXiv",
            "title matches",
        ],
        [
            "arXiv:2104.04692",
            "2017",
            f"Not All {title}",
            "Ashish Vaswani",
            "ACL 2021",
            "arXiv",
            "title differs",
        ],
    ]


def test_arxiv_paper_without_a_date_or_journal_is_listed(run: Runner) -> None:
    undated = (
        "<entry><id>http://arxiv.org/abs/1706.03762v1</id><title>Optics</title></entry>"
    )
    result = run(["Optics"], FakeRegistries(arxiv=feed(undated)))
    assert result.candidates[0][1] == "no year"
    assert result.candidates[0][4] == "arXiv"


def test_openalex_work_without_a_doi_or_details_is_listed_by_its_own_identifier(
    run: Runner,
) -> None:
    bare = {
        "id": "https://openalex.org/W9",
        "publication_year": True,
        "authorships": ["x", {"author": {}}],
    }
    result = run([TITLE], FakeRegistries(openalex=openalex(bare, "x")))
    assert result.candidates == [
        [
            "OpenAlex:W9",
            "no year",
            "no title",
            "no authors",
            "no venue",
            "OpenAlex",
            "title differs",
        ]
    ]


def test_crossref_work_without_a_usable_doi_is_left_out(run: Runner) -> None:
    result = run([TITLE], FakeRegistries(crossref=crossref(paper(DOI="none"))))
    assert result.candidates == []


def test_long_author_lists_and_cells_are_cut_and_markup_removed(run: Runner) -> None:
    names = [{"family": f"Name{n}"} for n in range(8)]
    work = paper(
        author=names, title=["<i>A</i> | b\x1b[31m"], **{"container-title": ["v" * 500]}
    )
    (cells,) = run([TITLE], FakeRegistries(crossref=crossref(work))).candidates
    assert cells[2] == "A / b [31m"
    assert cells[3].endswith("Name5; and 2 more")
    assert cells[4] == "v" * 200 + "..."


def test_each_registry_contributes_at_most_five(run: Runner) -> None:
    registries = FakeRegistries(
        crossref=crossref(*(paper(DOI=f"10.1000/{n}") for n in range(7))),
        openalex=openalex(*(alex_work(doi=f"10.2000/{n}") for n in range(7))),
        arxiv=feed(*(preprint(f"1706.0000{n}", "x") for n in range(7))),
        books=books(*(book(n, title="Other") for n in range(7))),
    )
    assert len(run([TITLE], registries).candidates) == 20


# Books


def test_editions_of_a_matching_book_are_listed_newest_first(run: Runner) -> None:
    registries = FakeRegistries(
        books=books(book()),
        editions=editions(
            edition(1, "1974"),
            edition(2, "Jan 1, 2002"),
            edition(3, "n.d."),
            edition(4, "2016", publishers=["Pearson", "", 3]),
        ),
    )
    result = run(["optics"], registries)

    assert [(cells[0], cells[1]) for cells in result.candidates] == [
        (f"isbn:{isbn_13(4)}", "2016"),
        (f"isbn:{isbn_13(2)}", "2002"),
        (f"isbn:{isbn_13(1)}", "1974"),
        (f"isbn:{isbn_13(3)}", "no year"),
    ]
    assert result.candidates[0][2:] == [
        "Optics",
        "Eugene Hecht",
        "Pearson",
        "Open Library",
        "title matches",
    ]


def test_year_lists_the_nearest_edition_first_among_matching_titles(
    run: Runner,
) -> None:
    registries = FakeRegistries(
        books=books(book()),
        editions=editions(
            edition(1, "1974"),
            edition(2, "2016"),
            edition(3, "2002", title="Optik"),
            edition(4, "2001"),
            edition(5, "undated"),
        ),
    )
    result = run(["Optics", "--year", "2002"], registries)
    assert [cells[1] for cells in result.candidates] == [
        "2001",
        "2016",
        "1974",
        "no year",
        "2002",
    ]
    assert result.candidates[-1][-1] == "title differs"


def test_only_ten_editions_are_listed_and_the_rest_counted(run: Runner) -> None:
    registries = FakeRegistries(
        books=books(book()),
        editions=editions(*(edition(n, str(1990 + n)) for n in range(13))),
    )
    result = run(["Optics"], registries)
    assert len(result.candidates) == 10
    assert (
        "Open Library: 3 more editions not listed; --year lists the nearest first"
        in result.lines
    )


def test_edition_with_the_title_is_listed_before_ten_newer_translations(
    run: Runner,
) -> None:
    translations = (edition(n, "2016", title="Optik") for n in range(10))
    registries = FakeRegistries(
        books=books(book()), editions=editions(*translations, edition(99, "1974"))
    )
    assert run(["Optics"], registries).labels[0] == f"isbn:{isbn_13(99)}"


def test_ten_editions_are_listed_without_a_note(run: Runner) -> None:
    registries = FakeRegistries(
        books=books(book()),
        editions=editions(*(edition(n, "1990") for n in range(10))),
    )
    assert len(run(["Optics"], registries).lines) == 11


def test_edition_is_known_by_its_first_valid_isbn(run: Runner) -> None:
    ten_digits = edition(1, "2003", isbn_13=None, isbn_10=["0521592712"])
    bad_then_good = edition(2, "2002", isbn_13=["9780521592711", 5, isbn_13(7)])
    none = edition(3, "2001", isbn_13=["9780521592711"])
    registries = FakeRegistries(
        books=books(book()), editions=editions(ten_digits, bad_then_good, none)
    )
    assert run(["Optics"], registries).labels == [
        "isbn:9780521592710",
        f"isbn:{isbn_13(7)}",
    ]


def test_title_given_with_its_subtitle_matches_book_and_editions(run: Runner) -> None:
    split = {"title": "Probability Theory", "subtitle": "The Logic of Science"}
    registries = FakeRegistries(
        books=books(book(1, **split)), editions=editions(edition(1, "2003", **split))
    )
    (cells,) = run(["Probability theory: the logic of science"], registries).candidates
    assert cells[2] == "Probability Theory: The Logic of Science"
    assert cells[-1] == "title matches"


def test_editions_come_from_a_book_whose_title_extends_the_one_asked_for(
    run: Runner,
) -> None:
    registries = FakeRegistries(
        books=books(
            book(title="Optics (2nd Edition) by Hecht"), book(2, title="Light")
        ),
        editions=editions(edition(1, "1987")),
    )
    assert run(["Optics"], registries).labels == [
        f"isbn:{isbn_13(1)}",
        "OpenLibrary:OL2W",
    ]


def test_editions_come_from_at_most_two_books_matching_titles_first(
    run: Runner,
) -> None:
    registries = FakeRegistries(
        books=books(book(1, title="Optics II"), book(2), book(3)),
        editions=editions(edition(1, "1987")),
    )
    result = run(["Optics"], registries)
    asked = [url for url in registries.requested if EDITIONS in url]
    assert ["OL2W" in asked[0], "OL3W" in asked[1], len(asked)] == [True, True, 2]
    assert result.labels == [f"isbn:{isbn_13(1)}", "OpenLibrary:OL1W"]


def test_book_whose_editions_have_no_isbn_is_listed_as_a_work(run: Runner) -> None:
    registries = FakeRegistries(
        books=books(book()), editions=editions(edition(1, "1974", isbn_13=[]))
    )
    assert run(["Optics"], registries).lines[1:] == [
        "OpenLibrary:OL1W | 1974 | Optics | Eugene Hecht | editions: 4"
        " | Open Library | title matches"
    ]


def test_book_without_a_usable_key_is_left_out(run: Runner) -> None:
    works = books(
        book(key="/works/../search"), book(key=None), book(key="/works/OL1W/x")
    )
    registries = FakeRegistries(books=works)
    assert run(["Optics"], registries).candidates == []
    assert not any(EDITIONS in url for url in registries.requested)


def test_book_without_details_is_listed(run: Runner) -> None:
    bare = book(
        title=None, author_name=[""], first_publish_year=None, edition_count=None
    )
    (cells,) = run(["Optics"], FakeRegistries(books=books(bare))).candidates
    assert cells[1:5] == ["no year", "no title", "no authors", "no venue"]


# Registries that do not answer


@pytest.mark.parametrize(
    ("registry", "name"),
    [
        ("crossref", "Crossref"),
        ("openalex", "OpenAlex"),
        ("arxiv", "arXiv"),
        ("books", "Open Library"),
    ],
)
@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (RegistryUnavailableError("host: HTTP 503"), "unavailable (host: HTTP 503)"),
        (None, "HTTP 404"),
        (b"<html", "malformed answer"),
        (b"[]", "malformed answer"),
    ],
)
def test_one_registry_failing_exits_1_and_keeps_the_others(
    run: Runner, registry: str, name: str, answer: Route, problem: str
) -> None:
    found: dict[str, Route] = {
        "crossref": crossref(paper()),
        "openalex": openalex(alex_work()),
    }
    result = run([TITLE], FakeRegistries(**{**found, registry: answer}))

    assert result.code == 1
    assert result.lines[0].startswith("3 of 4 registries answered; 1 candidates")
    (line,) = (line for line in result.lines if line.startswith(f"{name}: "))
    assert problem in line
    assert result.labels == ["doi:10.1007/bf02650179"]


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (RegistryUnavailableError("timed out"), "unavailable (timed out)"),
        (b"{}", "malformed answer (no list of entries)"),
    ],
)
def test_editions_that_cannot_be_read_exit_1_and_keep_the_books(
    run: Runner, answer: Route, problem: str
) -> None:
    registries = FakeRegistries(books=books(book(), book(2)), editions=answer)
    result = run(["Optics"], registries)
    assert result.code == 1
    assert (
        f"Open Library: editions of OpenLibrary:OL1W {problem}; "
        f"editions of OpenLibrary:OL2W {problem}" in result.lines
    )
    assert result.labels == ["OpenLibrary:OL1W", "OpenLibrary:OL2W"]


def test_output_is_utf_8_on_a_console_with_a_legacy_code_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    work = paper(author=[{"family": "Dvo\N{LATIN SMALL LETTER R WITH CARON}ák"}])
    registries = FakeRegistries(crossref=crossref(work))
    monkeypatch.setattr(find_record, "RegistryClient", lambda: registries)
    assert main([TITLE]) == 0
    sys.stdout.flush()
    assert "Dvo\N{LATIN SMALL LETTER R WITH CARON}ák" in raw.getvalue().decode("utf-8")


def test_output_goes_to_a_stream_that_has_no_encoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(find_record, "RegistryClient", FakeRegistries)
    assert main([TITLE]) == 0
    assert out.getvalue().startswith("4 of 4 registries answered")
