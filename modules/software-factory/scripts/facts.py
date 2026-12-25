"""What holds for one repo: the defaults of table.py, then the [repo.*] tables of the parts that are on, then those of
user.toml, then of account.toml."""
import table
from settings import Mistake, fits

FIELDS = table.under("[repo.*]")


def _fault(file, name, field, value):
    return table.fault(f"{file}, [repo.{table.toml(name)}]", "[repo.*]", field, value)


def held(repo, settings):
    """({field: (value, file, name or pattern it stands under)} of the lines that count for this repo, what is wrong
    with the others)."""
    good, wrong = {}, []
    for file, tables in settings.tables:
        for name in (n for n in tables if fits(repo, [n])):
            for field, value in tables[name].items():   # a later line takes the place of the one before
                if fault := _fault(file, name, field, value):
                    wrong.append(fault)
                else:
                    good[field] = (value, file, name)
    return good, wrong


def of(repo, settings, marker=None):
    """Every field, and under "wrong" what is wrong with this repo's lines. `marker`: the text of the repo's own
    .agents/deploys-on-merge, None without that file."""
    good, wrong = held(repo, settings)
    facts = {field: good[field][0] if field in good else setting.default for field, setting in FIELDS.items()}
    if isinstance(facts["deploys"], str):
        facts["deploys"] = {"": facts["deploys"]}
    if marker is not None:
        facts["deploys"] = {"": marker.strip().partition("\n")[0].strip() or "something"}
    return {**facts, "wrong": wrong}


def says_deploys(repo, settings, marker):
    """Whether the settings or the repo itself (`marker`) say what a merge there deploys, be it nothing."""
    return marker is not None or "deploys" in held(repo, settings)[0]


def mistakes(settings):
    """Every line in a [repo.*] table that can't be read, once."""
    return [Mistake(fault, (name,)) for file, tables in settings.tables for name, facts in tables.items()
            for field, value in facts.items() if (fault := _fault(file, name, field, value))]
