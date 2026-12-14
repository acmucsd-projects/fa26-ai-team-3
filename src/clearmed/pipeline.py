"""The ClearMed pipeline as a LangGraph state graph (owner: M4, integrates everyone's agent).

Shape the SME review asked for: a deterministic DAG, not open-ended recursion, with ONE bounded
loop (Verifier <-> Refiner, hard cap of MAX_REFINE_PASSES).

    Extractor -> Simplifier -> [Verifier <-> Refiner x<=2] -> Readability

Run:  python -m clearmed.pipeline   (needs Ollama installed + running locally — see models.py; no API key)
LangGraph docs: https://langchain-ai.github.io/langgraph/
"""
from __future__ import annotations

from typing import TypedDict

from . import checks
from .agents import extractor, readability, refiner, simplifier, verifier
from .eval_harness import glossary_jargon, load_glossary
from .retrieval import ensure_index, retrieve

MAX_REFINE_PASSES = 2  # the ONLY loop in the system


class PipelineState(TypedDict, total=False):
    source: str          # input: the original clinical text
    atoms: str           # Extractor output
    definitions: str     # retrieval output fed to the Simplifier
    draft: str           # current patient-friendly draft
    verdict: str         # Verifier output
    refine_passes: int   # loop counter
    final: str           # output: Readability result (or the draft, if the rewrite was rejected)
    first_draft: str     # Simplifier output, before any refining
    first_verdict: str   # first verdict, before any refining
    readability_output: str  # what Readability wrote, even when rejected
    readability_rejected: str  # why it was rejected, "" if kept
    refine_rejected: int       # how many Refiner edits were thrown away


def _extract(state: PipelineState) -> PipelineState:
    return {"atoms": extractor.extract(state["source"])}



def _simplify(state: PipelineState) -> PipelineState:
    # Use supplied definitions if the pipeline already has them.
    definitions = state.get("definitions", "")

    # Otherwise, search our glossary.
    if not definitions:
        ensure_index()  # builds the glossary search index the first time
        # Rank the glossary, then keep only terms the note really uses. Unfiltered matches ended up
        # in drafts as facts about the patient.
        used = tuple(glossary_jargon(state["source"])["terms"])
        ranked = retrieve(state["atoms"], k=len(load_glossary()))
        matches = [m for m in ranked if m.startswith(tuple(f"{t}{end}" for t in used for end in (":", " (")))] if used else []
        definitions = "\n".join(matches)

    # Pass the definitions to the Simplifier Agent.
    draft = simplifier.simplify(
        state["source"],
        state["atoms"],
        definitions
    )

    return {
        "draft": draft,
        "first_draft": draft,
        "definitions": definitions,
        "refine_passes": 0
    }


def _verify(state: PipelineState) -> PipelineState:
    # The original note goes in with the atoms, so a fact the Extractor lost can still be checked.
    facts = f"ORIGINAL NOTE:\n{state['source']}\n\nEXTRACTED FACTS:\n{state['atoms']}"
    verdict = verifier.verify(state["draft"], facts)
    verdict = checks.add_to_verdict(verdict, state["source"], state["draft"])
    out = {"verdict": verdict}
    if not state.get("refine_passes", 0):
        out["first_verdict"] = verdict
    return out


def _refine(state: PipelineState) -> PipelineState:
    draft = refiner.refine(state["draft"], state["verdict"], atoms=state["source"])
    out = {"refine_passes": state.get("refine_passes", 0) + 1}
    if checks.refine_problem(state["source"], state["draft"], draft):
        out["refine_rejected"] = state.get("refine_rejected", 0) + 1
    else:
        out["draft"] = draft
    return out


def _readability(state: PipelineState) -> PipelineState:
    # Reuse the glossary definitions M2 retrieved for the Simplifier, so terms are explained consistently.
    draft = state["draft"]
    polished = readability.polish(draft, definitions=state.get("definitions", ""))
    # Nothing verifies this step, so reject a rewrite that changes numbers or tacks on a section.
    problem = checks.rewrite_problem(draft, polished)
    return {"final": draft if problem else polished,
            "readability_output": polished, "readability_rejected": problem}


def _route_after_verify(state: PipelineState) -> str:
    """Bounded loop: refine again only if unfaithful AND under the pass cap."""
    faithful = '"faithful": true' in state.get("verdict", "").lower()
    if faithful or state.get("refine_passes", 0) >= MAX_REFINE_PASSES:
        return "readability"
    return "refiner"


def build_graph():
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(PipelineState)
    g.add_node("extractor", _extract)
    g.add_node("simplifier", _simplify)
    g.add_node("verifier", _verify)
    g.add_node("refiner", _refine)
    g.add_node("readability", _readability)

    g.add_edge(START, "extractor")
    g.add_edge("extractor", "simplifier")
    g.add_edge("simplifier", "verifier")
    g.add_conditional_edges("verifier", _route_after_verify, ["refiner", "readability"])
    g.add_edge("refiner", "verifier")  # back to the judge; refine_passes caps the loop
    g.add_edge("readability", END)
    return g.compile()


if __name__ == "__main__":
    print("Extractor -> Simplifier -> [Verifier <-> Refiner x<=2] -> Readability")
    graph = build_graph()
    # result = graph.invoke({"source": "<paste a de-identified clinical note>"})
    # print(result["final"])
