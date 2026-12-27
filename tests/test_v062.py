"""Clean-room tests for v0.6.2: multi-line L5K RC comments, N rungs, CONTROLLER header."""

from __future__ import annotations

from open_ab.parsers.logix_l5k import parse_l5k

_SYNTH_MULTILINE_L5K = """\
IE_VER := 2.25;

CONTROLLER LineCtrl (Description := "Synthetic cell",
                     ProcessorType := "1769-L30ER",
                     Major := 33,
                     RedundancyEnabled := 0)

    TAG
        StartPB : BOOL;
        StopPB : BOOL;
        RunCmd : BOOL;
        AutoMode : BOOL;
        AlarmBit : BOOL;
    END_TAG

    PROGRAM MainProgram (Main := "MainRoutine")
        ROUTINE MainRoutine
            RC: "Start/stop latch logic$N"
                "Uses operator $QStart$Q button and operator$'s permissive;"
                "$$100 check";
            N: [XIC(StartPB) ,XIC(RunCmd) ]
               XIO(StopPB)
               OTE(RunCmd);
            RC: "Single line comment";
            N: XIC(AutoMode) OTE(AlarmBit);
            "Stray quoted line that must be ignored";
        END_ROUTINE
    END_PROGRAM

END_CONTROLLER
"""


def test_l5k_multiline_controller_header() -> None:
    ir = parse_l5k(_SYNTH_MULTILINE_L5K, source_name="synth_cell.L5K")
    assert ir.controller.name == "LineCtrl"
    assert ir.controller.processor_type == "1769-L30ER"
    assert ir.controller.major_rev == "33"
    assert ir.controller.software_version == "33.00"
    assert ir.controller.description == "Synthetic cell"


def test_l5k_multiline_rc_comments_and_multiline_rungs() -> None:
    ir = parse_l5k(_SYNTH_MULTILINE_L5K, source_name="synth_cell.L5K")
    rungs = ir.programs[0].routines[0].rungs
    assert len(rungs) == 2

    r0 = rungs[0]
    assert r0.number == 0
    assert r0.neutral_text == "[XIC(StartPB) ,XIC(RunCmd) ] XIO(StopPB) OTE(RunCmd);"
    assert r0.comment == (
        "Start/stop latch logic\n"
        "Uses operator \"Start\" button and operator's permissive;"
        "$100 check"
    )

    r1 = rungs[1]
    assert r1.number == 1
    assert r1.neutral_text == "XIC(AutoMode) OTE(AlarmBit);"
    assert r1.comment == "Single line comment"


def test_l5k_controller_major_minor_version() -> None:
    l5k = """\
IE_VER := 2.24;
CONTROLLER TestMinor (
    ProcessorType := "1756-L83E",
    Major := 34,
    Minor := 2
)
END_CONTROLLER
"""
    ir = parse_l5k(l5k, source_name="minor.L5K")
    assert ir.controller.processor_type == "1756-L83E"
    assert ir.controller.software_version == "34.02"
