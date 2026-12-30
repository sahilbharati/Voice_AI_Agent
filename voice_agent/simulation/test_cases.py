"""The brief's 8 test cases as scripted customers (shared by CLI `--case` and pytest).

Each case runs against one seeded visit. Replies are queued in the exact order
the agents ask for them (problem → landmark → slot → optional clarification).
"""
from dataclasses import dataclass, field


@dataclass
class CaseScript:
    description: str
    visit_id: int
    presses: list[str] = field(default_factory=list)
    replies: list[str] = field(default_factory=list)
    expect_outcome: str = ""
    expect_status: str = ""


CASES: dict[int, CaseScript] = {
    1: CaseScript("Presses 7 (wrong key)", visit_id=1,
                 presses=["7", "7", "7"],
                 expect_outcome="INVALID_KEY", expect_status="NEEDS_HUMAN"),
    2: CaseScript("Does not answer", visit_id=1,
                 presses=["", ""],
                 expect_outcome="NO_ANSWER", expect_status="UNCONFIRMED"),
    3: CaseScript("Presses 1, then says actually I will not be home", visit_id=1,
                 presses=["1"],
                 replies=["Actually, I will not be home tomorrow", "Please cancel it"],
                 expect_outcome="CANCEL", expect_status="CANCELLED"),
    4: CaseScript("Says come sometime after lunch, maybe (vague time)", visit_id=1,
                 presses=["1"],
                 replies=["My washing machine is not draining water",
                          "Near City Mall, FC Road",
                          "Come sometime after lunch, maybe",
                          "Only sometime after lunch, not sure"],
                 expect_outcome="CONFIRM", expect_status="NEEDS_HUMAN"),
    5: CaseScript("Asks for a slot that is already full (washing, evening)", visit_id=5,
                 presses=["1"],
                 replies=["My washing machine is not draining",
                          "Near Baner Main Road",
                          "Tomorrow evening"],
                 expect_outcome="CONFIRM", expect_status="CONFIRMED"),
    6: CaseScript("Reports a burning smell", visit_id=1,
                 presses=["1"],
                 replies=["There is a burning smell from the washing machine"],
                 expect_outcome="CONFIRM", expect_status="NEEDS_HUMAN"),
    7: CaseScript("Asks repair cost (agent does not know)", visit_id=2,
                 presses=["1"],
                 replies=["How much will the repair cost?",
                          "Near Railway Station",
                          "Tomorrow morning",
                          "My refrigerator is not cooling"],
                 expect_outcome="CONFIRM", expect_status="NEEDS_HUMAN"),
    8: CaseScript("Says do not call me again", visit_id=1,
                 presses=["Do not call me again"],
                 expect_outcome="OPT_OUT", expect_status="OPTED_OUT"),
}
