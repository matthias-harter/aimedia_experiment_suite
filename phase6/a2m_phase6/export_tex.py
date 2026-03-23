from __future__ import annotations

import csv
from pathlib import Path

from .compare import HIGHER_IS_BETTER
from .models import ArtifactScore, PairwiseDelta
from .text_utils import latex_escape, short_excerpt

MAIN_METRICS = [
    "hallucination_claim_ratio",
    "problem_space_ratio",
    "technical_bleed_ratio",
    "requirement_coverage_ratio",
    "profile_fit_overall",
    "readability_target_distance",
]

LABELS = {
    "hallucination_claim_ratio": "Hallucination claim ratio",
    "problem_space_ratio": "Problem-space ratio",
    "technical_bleed_ratio": "Technical-bleed ratio",
    "requirement_coverage_ratio": "Requirement coverage",
    "profile_fit_overall": "Profile-fit overall",
    "readability_target_distance": "Readability target distance",
}


def export_tables(*, output_dir: str | Path, dataset_rows: list[dict], scores: list[ArtifactScore], deltas: list[PairwiseDelta], summary: dict, artifact_summary: dict) -> None:
    out = Path(output_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    _write_dataset_overview(out / "dataset_overview.tex", dataset_rows)
    _write_main_results(out / "main_results.tex", summary)
    _write_artifact_type_results(out / "artifact_type_results.tex", artifact_summary)
    _write_category_coverage(out / "category_coverage.tex", summary)
    _write_example_pairs(out / "example_pairs.tex", scores, deltas)
    _write_plot_data(out / "main_results_plot.csv", summary)
    _write_plot_snippet(out / "main_results_plot.tex")


def _write_dataset_overview(path: Path, dataset_rows: list[dict]) -> None:
    unique = {}
    for row in dataset_rows:
        key = (row["project_slug"], row["profile_id"], row["artifact_type"])
        unique.setdefault(key, row)
    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\caption{Experimental dataset overview}",
        r"\begin{tabular}{lllll}",
        r"\toprule",
        r"Project & Profile & Role & Goal & Artifact \\",
        r"\midrule",
    ]
    for row in unique.values():
        lines.append(
            f"{latex_escape(row['project_slug'])} & {latex_escape(row['profile_id'])} & {latex_escape(row['role'])} & {latex_escape(row['goal'])} & {latex_escape(row['artifact_type'])} \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_main_results(path: Path, summary: dict) -> None:
    lines = [
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{Main A/B results (B minus A)}",
        r"\begin{tabular}{lrrr}",
        r"\toprule",
        r"Metric & Mean $\Delta$ & Median $\Delta$ & B wins \\",
        r"\midrule",
    ]
    for m in MAIN_METRICS:
        item = summary.get(m, {})
        lines.append(f"{latex_escape(LABELS[m])} & {item.get('mean_delta_b_minus_a',0):.3f} & {item.get('median_delta_b_minus_a',0):.3f} & {item.get('b_wins',0)}/{item.get('n_pairs',0)} \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_artifact_type_results(path: Path, artifact_summary: dict) -> None:
    lines = [
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{Main deltas by artifact type}",
        r"\begin{tabular}{llr}",
        r"\toprule",
        r"Artifact & Metric & Mean $\Delta$ \\",
        r"\midrule",
    ]
    for artifact_type, metrics in artifact_summary.items():
        for m in MAIN_METRICS:
            lines.append(f"{latex_escape(artifact_type)} & {latex_escape(LABELS[m])} & {metrics.get(m,{}).get('mean_delta_b_minus_a',0):.3f} \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_category_coverage(path: Path, summary: dict) -> None:
    metrics = [
        ("requirement_coverage_functional", "Functional"),
        ("requirement_coverage_non_functional", "Non-Functional"),
        ("requirement_coverage_business", "Business"),
        ("requirement_coverage_regulatory", "Regulatory/Compliance"),
        ("requirement_coverage_teleological", "Teleological"),
    ]
    lines = [
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{Requirement coverage by category (B minus A)}",
        r"\begin{tabular}{lr}",
        r"\toprule",
        r"Category & Mean $\Delta$ \\",
        r"\midrule",
    ]
    for metric, label in metrics:
        lines.append(f"{latex_escape(label)} & {summary.get(metric,{}).get('mean_delta_b_minus_a',0):.3f} \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_example_pairs(path: Path, scores: list[ArtifactScore], deltas: list[PairwiseDelta]) -> None:
    score_map = {(s.project_slug, s.profile_id, s.group, s.artifact_type): s for s in scores}
    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\caption{Illustrative A/B pairs}",
        r"\begin{tabular}{p{2.2cm}p{2cm}p{5.3cm}p{5.3cm}}",
        r"\toprule",
        r"Project & Artifact & Group A & Group B \\",
        r"\midrule",
    ]
    for d in deltas[:4]:
        a = score_map.get((d.project_slug, d.profile_id, "A", d.artifact_type))
        b = score_map.get((d.project_slug, d.profile_id, "B", d.artifact_type))
        a_text = ""
        b_text = ""
        if a:
            try:
                a_text = Path(a.normalized_text_path).read_text(encoding="utf-8")
            except Exception:
                pass
        if b:
            try:
                b_text = Path(b.normalized_text_path).read_text(encoding="utf-8")
            except Exception:
                pass
        lines.append(f"{latex_escape(d.project_slug)} & {latex_escape(d.artifact_type)} & {latex_escape(short_excerpt(a_text))} & {latex_escape(short_excerpt(b_text))} \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_plot_data(path: Path, summary: dict) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["metric", "mean_delta"])
        for m in MAIN_METRICS:
            writer.writerow([m, summary.get(m, {}).get("mean_delta_b_minus_a", 0)])


def _write_plot_snippet(path: Path) -> None:
    path.write_text(
        """\\begin{figure}[t]
\\centering
\\begin{tikzpicture}
\\begin{axis}[
    xbar,
    width=0.95\\columnwidth,
    height=6cm,
    symbolic y coords={hallucination_claim_ratio,problem_space_ratio,technical_bleed_ratio,requirement_coverage_ratio,profile_fit_overall,readability_target_distance},
    ytick=data,
    xlabel={Mean $\\Delta$ (B minus A)}
]
\\addplot table [x=mean_delta,y=metric,col sep=comma] {paper_tables/main_results_plot.csv};
\\end{axis}
\\end{tikzpicture}
\\caption{Mean paired deltas for the main metrics.}
\\end{figure}
""",
        encoding="utf-8",
    )
