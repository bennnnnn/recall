"""A chemistry question about one compound gets its structure drawn without being asked.

The owner (2026-11-15): a student need not ask to see a molecule. A read names the compound
as the user wrote it; the name must be in the user's words, PubChem gives the structure, and
RDKit holds it to one molecule worth drawing. Anything else draws nothing.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.modules.chemistry import figure
from app.modules.chemistry.subject import ChemistryFigure


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


async def _in_process(fn: Any, *args: Any, **_kwargs: Any) -> Any:
    return fn(*args)


@pytest.mark.parametrize(
    ("name", "texts", "written"),
    [
        ("ibuprofen", ["What is Ibuprofen used for?"], True),
        ("acetic acid", ["Why is acetic   acid weak?"], True),
        ("ethanol", ["What is ethanolamine?"], False),
        ("caffeine", ["How much coffee is too much?"], False),
        ("glucose", ["now its molar mass", "Tell me about glucose."], True),
        ("", ["Tell me about glucose."], False),
        # A hydrate's half is no compound the user wrote (review); a sentence's end is no part.
        ("CuSO4", ["what is the molar mass of CuSO4·5H2O"], False),
        ("CuSO4", ["the molar mass of CuSO4.5H2O"], False),
        ("CuSO4", ["the molar mass of CuSO4.H2O"], False),
        ("H2O", ["what is HCl.H2O"], False),
        ("NaOH", ["how many mg is 0.0150 mol of NaOH."], True),
    ],
)
def test_the_name_must_be_the_user_s_own(name: str, texts: list[str], written: bool) -> None:
    assert figure.written_by_user(name, texts) is written


@pytest.mark.parametrize(
    ("smiles", "drawn"),
    [
        ("CCO", True),
        ("CC(=O)OC1=CC=CC=C1C(=O)O", True),
        ("[Na+].[Cl-]", False),  # a salt: two ions, no bonds to draw
        ("C", False),  # one atom besides hydrogen: a letter on the screen
        ("C1CC", False),  # RDKit cannot read it
        ("", False),
    ],
)
def test_only_one_valid_molecule_worth_drawing_is_drawn(smiles: str, drawn: bool) -> None:
    fence = figure.structure_fence(smiles, "the compound")
    assert (fence is not None) is drawn
    if fence is not None:
        assert fence.startswith("```smiles\nthe compound\n") and fence.endswith("\n```")


@pytest.mark.asyncio
async def test_a_question_about_one_compound_gets_its_structure() -> None:
    with (
        patch.object(figure, "read_compound", AsyncMock(return_value="ethanol")),
        patch.object(figure, "pubchem_structure", AsyncMock(return_value="CCO")),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        fence = await figure.draw_structure("Why does ethanol mix with water?", [], _settings())
    assert fence == "```smiles\nethanol\nCCO\n```"


@pytest.mark.asyncio
async def test_a_name_the_user_never_wrote_is_never_looked_up() -> None:
    lookup = AsyncMock(return_value="CCO")
    with (
        patch.object(figure, "read_compound", AsyncMock(return_value="ethanol")),
        patch.object(figure, "pubchem_structure", lookup),
    ):
        assert await figure.draw_structure("How do I make wine?", [], _settings()) is None
    lookup.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings",
    [_settings(teaching_figures_enabled=False), _settings(chemistry_enabled=False)],
    ids=["teaching-off", "chemistry-off"],
)
async def test_no_read_with_a_switch_off(settings: Settings) -> None:
    with patch.object(figure, "read_compound", AsyncMock()) as read:
        assert await figure.draw_structure("What is ibuprofen?", [], settings) is None
    read.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("asked", [True, False])
async def test_the_figure_draws_asked_or_to_teach(asked: bool) -> None:
    """Asked: "can u show me a picture" after a question about a compound no solve drew."""
    with patch.object(figure, "draw_structure", AsyncMock(return_value="fence")) as draw:
        assert await ChemistryFigure().draw("q", ["e"], _settings(), asked=asked) == "fence"
    assert draw.await_args is not None and draw.await_args.kwargs == {"asked": asked}


@pytest.mark.parametrize(
    ("smiles", "shown"),
    [
        # A salt as its ions, as PubChem writes them (RDKit spells chlorate Cl2+ and 3 O-).
        ("[O-]Cl(=O)=O.[K+]", "[O-]Cl(=O)=O.[K+]"),
        ("[OH-].[Na+]", "[H][O-].[Na+]"),
        # One atom besides its hydrogens is drawn with them: H-O-H, never a bare O.
        ("O", "[H]O[H]"),
        ("Cl", "[H]Cl"),
        ("CC(=O)O", "CC(=O)O"),
        ("c1ccccc1O", "OC1=CC=CC=C1"),
    ],
)
def test_a_compound_asked_to_see_is_drawn_salt_or_small(smiles: str, shown: str) -> None:
    assert figure.structure_fence(smiles, "it", True) == f"```smiles\nit\n{shown}\n```"


@pytest.mark.parametrize("smiles", ["[He]", "[Na+]", "[H][H]", "C1CC", ".".join(["O"] * 9)])
def test_a_lone_atom_a_bad_structure_or_a_crowd_is_never_drawn(smiles: str) -> None:
    assert figure.structure_fence(smiles, "it", True) is None


@pytest.mark.parametrize(
    ("written", "name"),
    [
        ("KClO3", "potassium chlorate"),
        ("kclo3", "potassium chlorate"),
        ("naoh", "sodium hydroxide"),
        ("CO2", None),
        ("ethanol", None),
    ],
)
def test_a_salt_written_as_its_formula_is_named_by_the_server(
    written: str, name: str | None
) -> None:
    assert figure.salt_name(written) == name


@pytest.mark.asyncio
async def test_a_salt_pubchem_knows_by_name_only_is_drawn_asked() -> None:
    """PubChem knows no "kclo3": the server names the salt, and its record is drawn."""
    looked: list[str] = []

    async def lookup(name: str) -> str | None:
        looked.append(name)
        return "[O-]Cl(=O)=O.[K+]" if name == "potassium chlorate" else None

    with (
        patch.object(figure, "read_compound", AsyncMock(return_value="kclo3")),
        patch.object(figure, "pubchem_structure", lookup),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        fence = await figure.draw_structure(
            "can u show me a picture",
            ["how many grams of kclo3 make 3.2 g of o2"],
            _settings(),
            asked=True,
        )
    assert fence == "```smiles\npotassium chlorate\n[O-]Cl(=O)=O.[K+]\n```"
    assert looked == ["kclo3", "potassium chlorate"]


@pytest.mark.asyncio
async def test_a_teaching_picture_names_no_salt() -> None:
    lookup = AsyncMock(return_value=None)
    with (
        patch.object(figure, "read_compound", AsyncMock(return_value="kclo3")),
        patch.object(figure, "pubchem_structure", lookup),
    ):
        assert await figure.draw_structure("the mass of kclo3", [], _settings()) is None
    assert lookup.await_count == 1


def test_a_reply_that_draws_a_molecule_gets_no_second() -> None:
    adapter = ChemistryFigure()
    assert adapter.whole("Here:\n\n```smiles\nCCO\n```")
    assert not adapter.whole("Ethanol is polar.")
    assert adapter.adds_to("Ethanol is polar.", "```smiles\nethanol\nCCO\n```")


@pytest.mark.asyncio
@pytest.mark.parametrize("gate", [AsyncMock(return_value=True), AsyncMock(side_effect=OSError)])
async def test_no_read_past_the_spend_cap_or_in_an_outage(gate: AsyncMock) -> None:
    """The read is a hint: past the spend cap, or with the spend read down, no structure."""
    with (
        patch("app.core.redis.get_redis_client", MagicMock()),
        patch("app.services.quota.global_spend_exceeded", gate),
        patch("app.gateways.structured_completion.complete_structured", AsyncMock()) as call,
    ):
        assert await figure.read_compound(_settings(), "What is ibuprofen?", []) is None
    call.assert_not_awaited()


@pytest.mark.asyncio
async def test_explicit_comparisons_keep_both_verified_structures_or_neither() -> None:
    from app.modules.chemistry.fence import enrich_chemistry_fences

    question = "Compare the shapes and bond angles of CO2 and H2O. Show both models."
    selected = figure.CompoundRead(name="CO2", second="H2O")
    lookup = AsyncMock(side_effect=["O=C=O", "O", "O=C=O", None])
    with (
        patch(
            "app.gateways.structured_completion.complete_structured",
            AsyncMock(return_value=selected),
        ),
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False)),
        patch("app.core.redis.get_redis_client", return_value=None),
        patch.object(figure, "pubchem_structure", lookup),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        pair = await figure.draw_structure(question, [], _settings(), asked=True)
        assert pair and pair.count("```smiles") == 2
        assert enrich_chemistry_fences(pair).count("```molecule3d") == 2
        assert await figure.draw_structure(question, [], _settings(), asked=True) is None
        lookup.reset_mock()
        assert (
            await figure.draw_structure("Draw CO2.", ["Show H2O."], _settings(), asked=True) is None
        )
        lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_comparison_cancels_the_other_structure_lookup() -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def lookup(name: str) -> str:
        if name == "ethanol":
            await started.wait()
            raise OSError("lookup failed")
        started.set()
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return "O"

    with (
        patch.object(figure, "read_compound", AsyncMock(return_value=("ethanol", "propanol"))),
        patch.object(figure, "pubchem_structure", lookup),
        pytest.raises(OSError, match="lookup failed"),
    ):
        await figure.draw_structure("Compare ethanol and propanol.", [], _settings(), asked=True)
    assert cancelled.is_set()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "view", "name"),
    [
        ("For 2H2 + O2 -> 2H2O I have 5 mol H2 and 2 mol O2. Animate it.", "balance", ""),
        ("For 2H₂ + O₂ → 2H₂O I have 5 mol H₂ and 2 mol O₂. Animate it.", "balance", ""),
        ("Draw the Lewis structure and shape of water.", "vsepr", "water"),
    ],
)
async def test_requested_scene_is_built_from_the_current_question(
    question: str, view: str, name: str, thread_sympy_executor: None
) -> None:
    import json

    selected = figure.CompoundRead.model_validate({"scene": view, "name": name})
    with patch.object(figure, "read_compound", AsyncMock(return_value=selected)):
        fence = await ChemistryFigure().draw(question, [], _settings(), asked=True)
        assert fence and fence.startswith("```chem_scene\n")
        scene = json.loads(fence.splitlines()[1])
        assert scene["kind"] == view
        if view == "balance":
            assert len(scene["transfers"]) == 6
            assert {r["element"]: r["left"] for r in scene["rows"]} == {"H": 4, "O": 2}
            assert all(r["left"] == r["right"] for r in scene["rows"])
        else:
            assert scene["geometry"] == "bent" and scene["lone_pairs"] == 2
        assert (
            await ChemistryFigure().draw("Draw NaCl", [question], _settings(), asked=True) is None
        )


@pytest.mark.asyncio
async def test_a_scene_of_an_earlier_compound_falls_back_to_its_structure() -> None:
    """ "Tell me about ammonia", then "draw its Lewis structure": nothing was drawn."""
    read = figure.CompoundRead(scene="vsepr", name="ammonia")
    line = "draw its Lewis structure"
    with (
        patch.object(figure, "read_compound", AsyncMock(return_value=read)),
        patch.object(figure, "pubchem_structure", AsyncMock(return_value="N")),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        fence = await figure.draw_structure(
            line, ["Tell me about ammonia"], _settings(), asked=True
        )
        assert fence and "```smiles" in fence
        assert await figure.draw_structure(line, ["Hi"], _settings(), asked=True) is None


@pytest.mark.parametrize(
    ("line", "name"),
    [
        ("Show me the structure of caffeine, please", "caffeine"),
        ("Draw the structure of benzene in 3D", "benzene"),
        ("Show me the structure of caffeine and aspirin", None),
    ],
)
def test_courtesy_and_view_words_are_no_second_target(line: str, name: str | None) -> None:
    from app.modules.chemistry.request import extract_compound_name

    assert extract_compound_name(line, whole_target=True) == name


@pytest.mark.asyncio
async def test_a_molecule_with_no_single_centre_gets_its_structure() -> None:
    """ "Draw the Lewis structure for ethanol": no shape is drawn round two carbons, and with
    the name in the question itself nothing was drawn at all."""
    read = figure.CompoundRead(scene="vsepr", name="ethanol")
    with (
        patch.object(figure, "read_compound", AsyncMock(return_value=read)),
        patch.object(figure, "pubchem_structure", AsyncMock(return_value="CCO")),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        fence = await figure.draw_structure(
            "Can you draw the Lewis structure for ethanol?", [], _settings(), asked=True
        )
    assert fence and "```smiles" in fence
