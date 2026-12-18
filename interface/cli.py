from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from core.agent import KriwilAgent
from pyfiglet import Figlet
from providers.model_router import test_providers

from memory.storage import (
    load_pending_memories,
    load_memories,
    search_memories,
    approve_memory,
    reject_memory,
    delete_memory,
    load_pending_updates,
    approve_memory_update,
    reject_memory_update,
    save_message,
    save_exchange
)

console = Console()

def create_logo(word, base_color, stripe_color, shadow_color):
    figlet = Figlet(font="Rebel")
    raw_logo = figlet.renderText(word)

    result = Text()

    for line in raw_logo.splitlines():
        for x, char in enumerate(line):

            if char == "█":

                if x % 9 == 0:
                    result.append(char, style=stripe_color)
                else:
                    result.append(char, style=base_color)

            elif char == "▒":
                result.append(char, style=shadow_color)

            else:
                result.append(char)

        result.append("\n")

    return result

def render_logo():
    kriwil = create_logo(
        "Kriwil",
        "#F7FAFE",
        "#F5F8FC",
        "#64748B"
    )

    ai = create_logo(
        "AI",
        "#3A8BEF",
        "#3B8CEF",
        "#174A85"
    )

    kriwil_lines = kriwil.split("\n")
    ai_lines = ai.split("\n")

    logo = Text()

    max_lines = max(
        len(kriwil_lines),
        len(ai_lines)
    )

    for i in range(max_lines + 1):
        logo.append("--  ", style="#345477")

        if i >= 1 and i < max_lines + 1:
            left = (
                kriwil_lines[i - 1]
                if i - 1 < len(kriwil_lines)
                else Text()
            )

            right = (
                ai_lines[i - 1]
                if i - 1 < len(ai_lines)
                else Text()
            )

            logo.append("   ")
            logo.append_text(left)
            logo.append("  ")
            logo.append_text(right)

        logo.append("\n")

    return logo

def show_welcome():
    console.clear()
    console.print()

    logo = render_logo()

    console.print(logo)

    console.print(
        "[dim]PERSONAL AI AGENT[/dim]"
    )

    console.print()

def handle_memory_command(command):

    parts = command.strip().split()

    if len(parts) == 2 and parts[1] == "show":
        show_saved_memories()
        return

    if len(parts) >= 3 and parts[1] == "search":
        keyword = " ".join(parts[2:])
        search_saved_memories(keyword)
        return

    if len(parts) == 2 and parts[1] == "pending":
        pending = load_pending_memories()

        if not pending:
            console.print(
                "[dim]Belum ada usulan ingatan.[/dim]"
            )
            return

        console.print(
            "\n[bold yellow]Daftar Usulan Ingatan[/bold yellow]"
        )

        for memory in pending:
            console.print(
                f"[cyan]ID {memory['id']}[/cyan] "
                f"[{memory['category']}] {memory['content']}"
            )

        console.print()
        return

    if len(parts) == 2 and parts[1] == "updates":
        show_pending_updates()
        return

    if (
        len(parts) == 4
        and parts[1] == "update"
        and parts[2] in ("approve", "reject")
    ):
        try:
            update_id = int(parts[3])
        except ValueError:
            console.print("[red]ID harus berupa angka.[/red]")
            return

        if parts[2] == "approve":
            success = approve_memory_update(update_id)

            if success:
                console.print(
                    "[green]Pembaruan ingatan berhasil disetujui.[/green]"
                )
            else:
                console.print(
                    "[red]Update tidak ditemukan atau ingatan lama sudah tidak ada.[/red]"
                )

        else:
            success = reject_memory_update(update_id)

            if success:
                console.print(
                    "[yellow]Usulan pembaruan ditolak.[/yellow]"
                )
            else:
                console.print(
                    "[red]Update tidak ditemukan.[/red]"
                )

        return

    if len(parts) == 3 and parts[1] in ("approve", "reject"):
        try:
            memory_id = int(parts[2])
        except ValueError:
            console.print("[red]ID harus berupa angka.[/red]")
            return

        if parts[1] == "approve":
            success = approve_memory(memory_id)

            if success:
                console.print(
                    "[green]Ingatan berhasil disetujui.[/green]"
                )
            else:
                console.print(
                    "[red]ID ingatan tidak ditemukan.[/red]"
                )

        else:
            success = reject_memory(memory_id)

            if success:
                console.print(
                    "[yellow]Usulan ingatan ditolak.[/yellow]"
                )
            else:
                console.print(
                    "[red]ID ingatan tidak ditemukan.[/red]"
                )

        return

    if len(parts) == 3 and parts[1] == "delete":
        try:
            memory_id = int(parts[2])
        except ValueError:
            console.print("[red]ID harus berupa angka.[/red]")
            return

        success = delete_memory(memory_id)

        if success:
            console.print(
                "[green]Ingatan berhasil dihapus.[/green]"
            )
        else:
            console.print(
                "[red]ID ingatan tidak ditemukan.[/red]"
            )

        return

    console.print(
        "[yellow]Perintah Memory Kriwil AI:[/yellow]\n"
        "/memory pending\n"
        "/memory approve ID\n"
        "/memory reject ID\n"
        "/memory show\n"
        "/memory search KATA\n"
        "/memory delete ID\n"
        "/memory updates\n"
        "/memory update approve ID\n"
        "/memory update reject ID"
    )

def show_saved_memories():
    memories = load_memories()

    if not memories:
        console.print("[dim]Belum ada ingatan tersimpan.[/dim]")
        return

    console.print("\n[bold green]Ingatan Tersimpan[/bold green]")

    for memory in memories:
        console.print(
            f"[cyan]ID {memory['id']}[/cyan] "
            f"[{memory['category']}] {memory['content']}"
        )

    console.print()


def show_pending_updates():
    updates = load_pending_updates()

    if not updates:
        console.print(
            "[dim]Belum ada usulan pembaruan ingatan.[/dim]"
        )
        return

    console.print(
        "\n[bold yellow]Usulan Pembaruan Ingatan[/bold yellow]"
    )

    for update in updates:
        console.print(
            f"\n[cyan]ID Update {update['id']}[/cyan]"
        )

        console.print(
            f"Memory ID: {update['memory_id']}"
        )

        console.print(
            f"[red]Lama:[/red] {update['old_content']}"
        )

        console.print(
            f"[green]Baru:[/green] {update['content']}"
        )

    console.print()


def search_saved_memories(keyword):
    memories = search_memories(keyword)

    if not memories:
        console.print(
            f"[yellow]Tidak ditemukan ingatan untuk '{keyword}'.[/yellow]"
        )
        return

    console.print(
        f"\n[bold green]Hasil pencarian: {keyword}[/bold green]"
    )

    for memory in memories:
        console.print(
            f"[cyan]ID {memory['id']}[/cyan] "
            f"[{memory['category']}] {memory['content']}"
        )

    console.print()

def handle_model_command(command):

    parts = command.strip().split()

    if len(parts) == 2 and parts[1] == "test":

        console.print(
            "\n[bold cyan]Model Provider Diagnostics[/bold cyan]\n"
        )

        console.print(
            "[dim]Testing all configured providers...[/dim]\n"
        )

        results = test_providers()

        online_count = 0

        for result in results:

            name = result["name"]
            status = result["status"]

            if status == "ONLINE":
                console.print(
                    f"[green][ONLINE][/green]  {name}"
                )
                online_count += 1

            elif status == "DISABLED":
                console.print(
                    f"[dim][DISABLED][/dim]  {name}"
                )

            elif status == "NOT CONFIGURED":
                console.print(
                    f"[dim][NOT CONFIGURED]  {name}[/dim]"
                )

            else:
                error = result.get("error", "Unknown error")
                detail = result.get("detail", "")

                console.print(
                    f"[red][OFFLINE][/red]  {name} "
                    f"[dim]({error})[/dim]"
                )

                if detail:
                    console.print(f"  [dim]{detail}[/dim]")

        console.print(
            f"\n[bold]{online_count}/{len(results)} "
            "providers available.[/bold]\n"
        )

        return

    console.print(
        "[yellow]Perintah Model Kriwil AI:[/yellow]\n"
        "/models test"
    )

def start_cli():
    show_welcome()

    agent = KriwilAgent()

    console.print(
        "[bold green]Kriwil AI is ready.[/bold green]"
    )

    console.print(
        "[dim]Type /exit to quit[/dim]\n"
    )

    while True:
        try:
            user_input = console.input(
                "[bold #3A8BEF]❯ [/bold #3A8BEF]"
            )

            if user_input.strip().lower() == "/exit":
                console.print(
                    "\n[dim]See you again![/dim]"
                )
                break

            if not user_input.strip():
                continue

            if user_input.strip().lower().startswith("/memory"):
                handle_memory_command(user_input)
                continue

            if user_input.strip().lower().startswith("/models"):
                handle_model_command(user_input)
                continue

            with console.status(
                "[dim]Kriwil is thinking...[/dim]"
            ):
                response = agent.chat(user_input)

            console.print(
                "\n[bold bright_cyan]Kriwil[/bold bright_cyan]"
            )

            console.print(f"{response}\n")

            if agent.last_proposed_updates:
                console.print(
                    "\n[bold yellow]Usulan pembaruan ingatan:[/bold yellow]"
                )

                for update in agent.last_proposed_updates:
                    console.print(
                        f"\nMemory ID {update['memory_id']}"
                    )

                    console.print(
                        f"[red]Lama:[/red] {update['old_content']}"
                    )

                    console.print(
                        f"[green]Baru:[/green] {update['content']}"
                    )

                console.print(
                    "\n[dim]Ketik /memory updates untuk meninjau usulan.[/dim]\n"
                )

        except KeyboardInterrupt:
            console.print("\n[dim]Session interrupted.[/dim]")
            break

        except Exception as error:
            console.print(
                f"\n[bold red]Error:[/bold red] {error}\n"
            )
