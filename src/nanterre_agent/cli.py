"""Interface en ligne de commande (CLI) pour l'agent Coursenligne Paris Nanterre."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from .services import NanterreAgentService

app = typer.Typer(
    name="nanterre-agent",
    help="Agent hybride Paris Nanterre (Coursenligne) avec sorties .docx et serveur MCP.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def status() -> None:
    """Affiche l'état des méthodes d'authentification configurées."""
    svc = NanterreAgentService()
    info = svc.connection_status()

    table = Table(title="État de connexion — Coursenligne Paris Nanterre")
    table.add_column("Paramètre", style="bold cyan")
    table.add_column("Valeur")
    for k, v in info.items():
        table.add_row(k, str(v))
    console.print(table)


@app.command()
def login(
    timeout: int = typer.Option(180, help="Temps maximal en secondes pour valider le CAS + MFA."),
) -> None:
    """Ouvre Chromium pour se connecter au CAS de Paris Nanterre (MFA) et sauvegarder la session."""
    svc = NanterreAgentService()
    console.print(
        "[bold blue]Ouverture du navigateur sur Coursenligne Paris Nanterre...[/bold blue]\n"
        "Connectez-vous avec votre compte universitaire et validez le MFA."
    )
    path = svc.login_cas_mfa(timeout_seconds=timeout, headless=False)
    console.print(f"[bold green]Session sauvegardée :[/bold green] {path}")


@app.command()
def devoirs(
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Chemin du fichier .docx."),
    course: Optional[str] = typer.Option(None, "--course", "-c", help="Filtrer par nom de cours."),
    ical: Optional[Path] = typer.Option(None, "--ical", help="Fichier .ics complémentaire."),
) -> None:
    """Génère la synthèse priorisée des devoirs à rendre au format .docx."""
    svc = NanterreAgentService()
    snapshot, out_path = svc.generate_assignments_report(
        output_path=output,
        ical_file=ical,
        course_filter=course,
    )
    console.print(f"[bold green]Synthèse générée :[/bold green] {out_path}")
    console.print(f"Devoirs analysés : {len(snapshot.assignments)} | Sources : {', '.join(snapshot.sources_used) or 'aucune'}")
    for w in snapshot.warnings:
        console.print(f"[yellow]Attention :[/yellow] {w}")


@app.command()
def calendrier(
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Chemin du calendrier .docx."),
    ical: Optional[Path] = typer.Option(None, "--ical", help="Fichier .ics source ou complémentaire."),
    also_ics: bool = typer.Option(False, "--also-ics", help="Génère aussi un fichier .ics compagnon."),
) -> None:
    """Génère le calendrier des échéances au format .docx."""
    svc = NanterreAgentService()
    snapshot, docx_path, ics_path = svc.generate_calendar_report(
        output_path=output,
        ical_file=ical,
        also_export_ics=also_ics,
    )
    console.print(f"[bold green]Calendrier .docx généré :[/bold green] {docx_path}")
    if ics_path:
        console.print(f"[bold green]Calendrier .ics généré :[/bold green] {ics_path}")
    console.print(f"Événements : {len(snapshot.events)}")


@app.command()
def agreger(
    course: Optional[str] = typer.Option(None, "--course", "-c", help="Filtrer par nom de cours."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Chemin du dossier .docx."),
    no_download: bool = typer.Option(False, "--no-download", help="Inventorie sans télécharger les fichiers."),
) -> None:
    """Agrège les documents de cours et génère un dossier consolidé .docx."""
    svc = NanterreAgentService()
    resources, docx_path, warnings = svc.aggregate_course_documents(
        course_filter=course,
        download_files=not no_download,
        output_path=output,
    )
    console.print(f"[bold green]Dossier documentaire .docx généré :[/bold green] {docx_path}")
    console.print(f"Ressources traitées : {len(resources)}")
    for w in warnings:
        console.print(f"[yellow]Attention :[/yellow] {w}")


@app.command("serve-mcp")
def serve_mcp() -> None:
    """Démarre le serveur MCP sur stdio (Antigravity / Claude / Cursor)."""
    from .mcp_server import main

    main()


if __name__ == "__main__":
    app()
