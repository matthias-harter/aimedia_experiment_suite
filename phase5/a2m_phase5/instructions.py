from __future__ import annotations

from pathlib import Path


LANGUAGE_NAMES = {
    "de": "Deutsch",
    "en": "English",
}


def load_context_profile(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _lang_text(language: str, de: str, en: str) -> str:
    return de if language == "de" else en


def _with_profile(language: str, base: str, context_profile: str | None) -> str:
    profile = (context_profile or "").strip()
    if not profile:
        return base.strip()
    heading = "Canonical English steering profile (not source material):"
    return f"{base.strip()}\n\n{heading}\n{profile}".strip()


def build_notebook_config_prompt(project_label: str, context_profile: str, language: str) -> str:
    return _lang_text(
        language,
        f"""
Verwende das folgende Profil als benutzerdefinierte Notebook-Konfiguration.

Wichtige Regeln:
- Das Profil ist KEINE inhaltliche Quelle.
- Nutze das Profil ausschließlich zur Steuerung von Ton, Abstraktionsniveau, Terminologie, Erklärungstiefe und Perspektive.
- Verwende für faktische Aussagen ausschließlich die hochgeladenen Quellen des Notebooks.
- Erfinde keine Features, Risiken oder Geschäftsziele, die in den Quellen nicht belegt sind.
- Wenn Informationen in den Quellen fehlen, markiere Unsicherheit explizit.
- Passe alle generierten Medien an Rolle, Ziel und Kenntnisstand des Profils an.

Projektlabel: {project_label}

Profil:
{context_profile}
""".strip(),
        f"""
Use the following profile as the notebook's custom configuration.

Rules:
- The profile is NOT factual source material.
- Use it only to control tone, abstraction level, terminology, explanatory depth, and perspective.
- For factual claims, rely only on the notebook's uploaded sources.
- Do not invent features, risks, or business goals that are not supported by the sources.
- If the sources do not support a point, state the uncertainty explicitly.
- Adapt all generated media to the role, goal, and knowledge level captured in the profile.

Project label: {project_label}

Profile:
{context_profile}
""".strip(),
    )


def build_audio_instructions(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Erzeuge einen Audio Overview in deutscher Sprache.

Rahmenbedingungen:
- Nutze ausschließlich die hochgeladenen Quellen dieses Notebooks für Fakten.
- Vermeide Halluzinationen. Wenn ein Punkt in den Quellen nicht klar belegt ist, markiere ihn als Unsicherheit.
- Überfrachte die Darstellung nicht mit unnötigen Implementierungsdetails.
- Arbeite Nutzen, Zweck, Architekturidee, Risiken und Relevanz für die Zielgruppe klar heraus.
- Verwende eine natürliche, gut hörbare Struktur mit klaren Übergängen.

Projektlabel: {project_label}
""",
        f"""
Generate the audio overview in English.

Constraints:
- Use only the notebook's uploaded sources for facts.
- Avoid hallucinations. If something is not clearly supported by the sources, present it as uncertainty.
- Do not overload the output with unnecessary implementation detail.
- Emphasize purpose, value, architectural idea, risks, and relevance for the audience.
- Use a natural spoken structure with clear transitions.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)


def build_video_instructions(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Erzeuge einen kurzen, klar strukturierten Video-Überblick in deutscher Sprache.

Anforderungen:
- Nutze ausschließlich die hochgeladenen Quellen für Fakten.
- Stelle Zweck, Nutzen, Risiken und Kernideen deutlich heraus.
- Vermeide Implementierungsdetails, sofern sie für die Zielgruppe nicht entscheidend sind.
- Keine unbelegten Behauptungen.

Projektlabel: {project_label}
""",
        f"""
Generate a concise video overview in English.

Requirements:
- Use only the uploaded sources for facts.
- Emphasize purpose, value, risks, and core ideas.
- Avoid implementation detail unless it is essential for the audience.
- No unsupported claims.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)


def build_report_title(project_label: str, language: str) -> str:
    return _lang_text(language, f"AIMEDIA-Analyse - {project_label}", f"AIMEDIA Analysis - {project_label}")


def build_report_description(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Erstelle einen strukturierten Bericht in deutscher Sprache.

Anforderungen:
- Nutze ausschließlich die hochgeladenen Quellen für Fakten.
- Stelle Zweck, Kernfunktionen, relevante Nicht-Funktionalitäten, Risiken und den geschäftlichen bzw. didaktischen Mehrwert klar dar.
- Vermeide unbelegte Behauptungen.
- Schreibe so, dass die Zielgruppe den Bericht direkt verwenden kann.

Projektlabel: {project_label}
""",
        f"""
Create a structured report in English.

Requirements:
- Use only the uploaded sources for facts.
- Make purpose, core functions, relevant non-functional aspects, risks, and business or didactic value clear.
- Avoid unsupported claims.
- Write the report so the target audience can use it directly.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)


def build_report_append(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Zusatzanweisung:
- Fasse das Projekt adressatengerecht zusammen.
- Benenne Unsicherheiten explizit.
- Betone Relevanz und Nutzen für die Zielgruppe.

Projektlabel: {project_label}
""",
        f"""
Additional guidance:
- Summarize the project in a way that fits the target audience.
- Make uncertainties explicit.
- Emphasize relevance and value for the audience.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)


def build_report_custom_prompt(
    project_label: str,
    context_profile: str,
    language: str,
    report_format: str,
    report_append: str | None = None,
) -> str:
    format_label = {
        "briefing-doc": _lang_text(language, "Briefing-Dokument", "briefing document"),
        "study-guide": _lang_text(language, "Study Guide", "study guide"),
        "blog-post": _lang_text(language, "Blog-Post", "blog post"),
        "custom": _lang_text(language, "strukturierter Bericht", "structured report"),
    }.get(report_format, _lang_text(language, "strukturierter Bericht", "structured report"))

    base = _lang_text(
        language,
        f"""
Erstelle ein {format_label} in deutscher Sprache.

Wichtige Regeln:
- Nutze ausschließlich die hochgeladenen Quellen dieses Notebooks für Fakten.
- Vermeide Halluzinationen. Wenn etwas nicht klar belegt ist, markiere die Unsicherheit explizit.
- Vermeide unnötige Implementierungsdetails, sofern sie für die Zielgruppe nicht entscheidend sind.
- Strukturiere den Bericht klar, adressatengerecht und direkt nutzbar.
- Hebe Zweck, Kernfunktionen, relevante nicht-funktionale Aspekte, Risiken, Grenzen und Nutzen klar hervor.

Pflichtstruktur:
1. Executive Summary
2. Purpose and Stakeholder Relevance
3. Core Capabilities / Key Themes
4. Risks, Constraints, and Open Uncertainties
5. Actionable Insights / Recommended Next Steps

Projektlabel: {project_label}
""",
        f"""
Create a {format_label} in English.

Rules:
- Use only the notebook's uploaded sources for facts.
- Avoid hallucinations. If something is not clearly supported by the sources, state the uncertainty explicitly.
- Avoid unnecessary implementation detail unless it is essential for the audience.
- Structure the report clearly so the target audience can use it directly.
- Make purpose, core capabilities, relevant non-functional aspects, risks, limitations, and value explicit.

Required structure:
1. Executive Summary
2. Purpose and Stakeholder Relevance
3. Core Capabilities / Key Themes
4. Risks, Constraints, and Open Uncertainties
5. Actionable Insights / Recommended Next Steps

Project label: {project_label}
""",
    )
    if report_append and report_append.strip():
        base = f"{base.strip()}\n\nAdditional report guidance:\n{report_append.strip()}"
    return _with_profile(language, base, context_profile)


def build_quiz_instructions(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Erzeuge ein Quiz in deutscher Sprache.
- Nutze nur die hochgeladenen Quellen für Fakten.
- Bevorzuge Verständnis- und Transferfragen statt auswendig lernbarer Details.

Projektlabel: {project_label}
""",
        f"""
Generate a quiz in English.
- Use only the uploaded sources for facts.
- Prefer understanding and transfer questions over rote-detail recall.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)


def build_flashcards_instructions(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Erzeuge Lernkarten in deutscher Sprache.
- Nutze nur die hochgeladenen Quellen für Fakten.
- Formuliere prägnant und sachlich.

Projektlabel: {project_label}
""",
        f"""
Generate flashcards in English.
- Use only the uploaded sources for facts.
- Keep the cards concise and factual.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)


def build_infographic_instructions(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Erzeuge eine Infografik in deutscher Sprache.
- Nutze ausschließlich die hochgeladenen Quellen für Fakten.
- Strukturiere nach Zweck, Kernideen, Risiken und Nutzen.
- Vermeide unbelegte Aussagen.

Projektlabel: {project_label}
""",
        f"""
Generate an infographic in English.
- Use only the uploaded sources for facts.
- Structure around purpose, core ideas, risks, and value.
- Avoid unsupported claims.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)


def build_slide_instructions(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Erzeuge ein Folienset in deutscher Sprache.
- Nutze ausschließlich die hochgeladenen Quellen für Fakten.
- Fokus auf klare Kernaussagen statt Detailüberladung.

Projektlabel: {project_label}
""",
        f"""
Generate a slide deck in English.
- Use only the uploaded sources for facts.
- Focus on clear key messages instead of excessive detail.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)


def build_data_table_instructions(project_label: str, context_profile: str, language: str) -> str:
    base = _lang_text(
        language,
        f"""
Erzeuge eine strukturierte Datentabelle in deutscher Sprache.
- Nutze nur die hochgeladenen Quellen für Fakten.
- Wähle Spalten, die für Vergleich, Analyse und Kommunikation nützlich sind.
- Vermeide unbelegte oder spekulative Einträge.

Projektlabel: {project_label}
""",
        f"""
Generate a structured data table in English.
- Use only the uploaded sources for facts.
- Choose columns that are useful for comparison, analysis, and communication.
- Avoid unsupported or speculative entries.

Project label: {project_label}
""",
    )
    return _with_profile(language, base, context_profile)
