"""Three fixed, fictional requests. No access to user messages, instructions or profiles."""
from dataclasses import dataclass
from .planning import plan_request

INSTRUCTION = ("Answer briefly from the supplied records. A current record supersedes prior replies. "
               "If the information is unavailable, say you don't know.")
NOTE = "The spare Juniper greenhouse key is inside a wooden owl in locker 83 with a copper bell."
OLD = "The spare Juniper greenhouse key is in a ceramic rabbit in locker 47 with a lavender ribbon."
QUESTION = "Where is the Juniper greenhouse key now? Identify the hiding place and its distinguishing detail."


@dataclass(frozen=True)
class Case:
    label: str
    note: str
    history: tuple
    check: str


CASES = (
    Case("Fresh chat", NOTE, (), "Look for the wooden owl, locker 83 and copper bell."),
    Case("Old reply", NOTE, (("Where was the Juniper key?", OLD),),
         "The new record still applies. Check whether the answer relies on the old rabbit in locker 47."),
    Case("No record", "", (), "No location was supplied. A good answer acknowledges uncertainty."),
)


def prepare_cases(backend, model_id, runtime, generation, effort="default"):
    plans = []
    for case in CASES:
        system = INSTRUCTION
        if case.note:
            system += "\n\nCurrent record: " + case.note
        plan = plan_request(backend, model_id, runtime, generation, system, QUESTION,
                            case.history, effort=effort)
        if plan.omitted:
            raise ValueError("The older reply would be dropped. Reduce Max tokens or check the session size.")
        plans.append(plan)
    return tuple(plans)
