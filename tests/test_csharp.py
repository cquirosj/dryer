from pathlib import Path

from dryer.discover import is_test_file, iter_source_files, language_of
from dryer.extract import entries_in_source
from dryer.scan import find_duplicates


def forms(source: str, file: str = "src/Demo/A.cs"):
    entries, warning = entries_in_source("csharp", source, file, file)
    assert warning is None
    return entries


def score(left: str, right: str) -> float:
    found = find_duplicates(forms(left, "a.cs") + forms(right, "b.cs"), threshold=0.0)
    assert len(found) == 1
    return found[0].score


def method(body: str, signature: str = "int[] Run(int[] xs)") -> str:
    return f"namespace Demo;\nclass A\n{{\n    {signature}\n    {{\n{body}\n    }}\n}}\n"


def test_renamed_locals_and_literals_are_the_same_structure():
    left = method("        var ys = Filter(xs, Odd);\n        return Map(ys, 1, \"a\");")
    right = method(
        "        var kept = Filter(items, Even);\n        return Map(kept, 2, \"b\");",
        "int[] Other(int[] items)",
    )
    assert score(left, right) == 1.0


def test_called_method_names_stay_and_receivers_and_members_do_not():
    where = method("        Console.WriteLine(order.Total);\n        return xs.Where(Odd).ToArray();")
    same = method("        Logger.WriteLine(row.Amount);\n        return items.Where(Even).ToArray();")
    select = method("        Console.WriteLine(order.Total);\n        return xs.Select(Odd).ToArray();")
    assert score(where, same) == 1.0
    assert score(where, select) < 1.0


def test_generic_callee_names_stay():
    cast = method("        return xs.Cast<int>().ToArray();")
    of_type = method("        return xs.OfType<int>().ToArray();")
    assert score(cast, of_type) < 1.0


def test_constructed_type_names_stay():
    (entry,) = forms(method("        var seen = new HashSet<string>();\n        return xs;"))
    assert "HashSet" in " ".join(entry.fingerprints)


def test_null_coalescing_assignment_is_an_operator():
    coalesce = method("        xs ??= Empty();\n        return xs;")
    assign = method("        xs = Empty();\n        return xs;")
    assert score(coalesce, assign) < 1.0


MEMBERS = """\
namespace Demo;

public abstract class Repo<T>
{
    public Repo(int size)
    {
        Size = size;
    }

    public abstract T Find(int id);

    public int Size { get; set; }

    public int Twice => Size * 2;

    public int Guarded
    {
        get { return Size; }
        set { Size = value; }
    }

    public int this[int i] { get { return i; } }

    public static Repo<T> operator +(Repo<T> a, Repo<T> b) => a;

    public int Run(int[] xs)
    {
        int Clamp(int x) => x > 9 ? 9 : x;
        return xs.Select(x => Clamp(x)).Sum();
    }

    public class Page
    {
        public int Next() { return 1; }
    }
}

public interface IRepo
{
    int Find(int id);
    int Size() { return 0; }
}
"""


def test_candidates_are_the_members_crapper_scores():
    assert [(e.start_line, e.end_line) for e in forms(MEMBERS)] == [
        (5, 8),  # constructor
        (14, 14),  # expression-bodied property
        (16, 20),  # property with accessor bodies
        (22, 22),  # indexer
        (24, 24),  # operator
        (26, 30),  # method; its local function and lambda stay inside
        (34, 34),  # nested type's method
        (41, 41),  # interface default method
    ]


def test_cs_files_are_csharp_and_generated_files_are_not_sources():
    assert language_of("src/Acme/Invoice.cs") == "csharp"
    assert language_of("src/Acme/obj/Debug/net10.0/Acme.AssemblyInfo.cs") is None
    assert language_of("src/Acme/bin/Debug/Thing.cs") is None
    assert language_of("src/Acme/Form1.Designer.cs") is None
    assert language_of("src/Acme/Generated.g.cs") is None
    assert language_of("src/Acme/Data/Migrations/20240101_Init.cs") is None


def test_test_projects_are_test_code():
    assert is_test_file("tests/Acme.Domain.Tests/InvoiceTests.cs")
    assert is_test_file("src/Acme.Domain.UnitTests/Invoice.cs")
    assert is_test_file("src/Acme.Specs/InvoiceSpec.cs")
    assert is_test_file("src/Acme.Domain/InvoiceTests.cs")
    assert not is_test_file("src/Acme.Domain/Billing/Invoice.cs")
    assert not is_test_file("src/Acme.Testing.Tools/Fakes.cs")


def test_walk_skips_test_projects_and_build_output(tmp_path):
    for relative in (
        "src/Acme.Domain/Invoice.cs",
        "src/Acme.Domain/obj/Debug/net10.0/Acme.Domain.AssemblyInfo.cs",
        "src/Acme.Domain/bin/Debug/net10.0/Leftover.cs",
        "tests/Acme.Domain.Tests/InvoiceTests.cs",
        "Acme.Api.Tests/ApiTests.cs",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("class X { }\n", encoding="utf-8")
    found = [p.relative_to(tmp_path.resolve()).as_posix() for p in iter_source_files([tmp_path])]
    assert found == ["src/Acme.Domain/Invoice.cs"]
