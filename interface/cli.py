from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from core.agent import KriwilAgent
from memory.manager import MemoryManager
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
    save_exchange,
    list_sessions,
    memory_stats,
    get_memory,
    get_memory_versions,
    archive_memory,
    restore_memory
)

console = Console()
memory_manager = MemoryManager()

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


def show_help():
    console.print("\n[bold cyan]Perintah Kriwil AI[/bold cyan]")
    console.print("[bold]Percakapan[/bold]")
    console.print("/new                 Buat sesi percakapan baru")
    console.print("/sessions, /session  Tampilkan daftar sesi")
    console.print("/switch ID           Berpindah ke sesi tertentu")
    console.print("/history             Tampilkan riwayat sesi aktif")
    console.print("/models test         Periksa koneksi provider AI")
    console.print("\n[bold]Memori[/bold]")
    console.print("/memory stats        Statistik memori")
    console.print("/memory show         Tampilkan memori aktif")
    console.print("/memory pending      Tampilkan usulan memori")
    console.print("/memory approve ID   Setujui usulan memori")
    console.print("/memory reject ID    Tolak usulan memori")
    console.print("/memory updates      Tampilkan usulan pembaruan")
    console.print("/memory update approve ID | /memory update reject ID")
    console.print("/memory detail ID    Detail dan riwayat versi memori")
    console.print("/memory search KATA  Cari memori")
    console.print("/memory related ID   Tampilkan ingatan terkait")
    console.print("/memory conflicts    Periksa potensi konflik ingatan")
    console.print("/memory stale [HARI] Tampilkan ingatan lama untuk ditinjau")
    console.print("/memory context KATA Lihat konteks yang akan dipakai agent")
    console.print("/memory archive ID   Arsipkan memori")
    console.print("/memory archived     Tampilkan memori arsip")
    console.print("/memory restore ID   Pulihkan memori arsip")
    console.print("/memory delete ID    Hapus satu memori secara permanen")
    console.print("/help                Tampilkan bantuan ini")
    console.print("/exit                Keluar dari Kriwil AI\n")

def handle_memory_command(command):

    parts = command.strip().split()

    if len(parts) == 2 and parts[1] == "stats":
        stats = memory_stats()
        console.print("\n[bold cyan]Statistik Memori[/bold cyan]")
        console.print(f"Aktif: {stats['active']} | Diarsipkan: {stats['archived']}")
        console.print(f"Menunggu persetujuan: {stats['pending']} | Usulan pembaruan: {stats['pending_updates']}")
        console.print(f"Riwayat versi: {stats['versions']}\n")
        return

    if len(parts) == 3 and parts[1] == "detail":
        try: memory_id = int(parts[2])
        except ValueError:
            console.print("[red]ID harus berupa angka.[/red]"); return
        memory = get_memory(memory_id)
        if not memory:
            console.print("[red]Ingatan tidak ditemukan.[/red]"); return
        console.print(f"\n[bold cyan]Detail Memori ID {memory_id}[/bold cyan]")
        console.print(f"Kategori: {memory['category']} | Status: {memory['status']} | Kepentingan: {memory['importance']}/5")
        console.print(f"Dibuat: {memory['created_at']} | Diperbarui: {memory['updated_at']} | Terakhir diakses: {memory['last_accessed_at']}")
        console.print(memory['content'])
        versions = get_memory_versions(memory_id)
        if versions:
            console.print("\n[bold]Riwayat perubahan[/bold]")
            for version in versions:
                console.print(f"v{version['id']} ({version['changed_at']}): {version['old_content']} -> {version['new_content']}")
        console.print(); return

    if len(parts) == 2 and parts[1] == "archived":
        archived = [m for m in load_memories(include_archived=True) if m['status'] == 'archived']
        if not archived:
            console.print("[dim]Belum ada ingatan yang diarsipkan.[/dim]"); return
        for memory in archived:
            console.print(f"[cyan]ID {memory['id']}[/cyan] [{memory['category']}] {memory['content']}")
        console.print(); return

    if len(parts) == 3 and parts[1] in ("archive", "restore"):
        try: memory_id = int(parts[2])
        except ValueError:
            console.print("[red]ID harus berupa angka.[/red]"); return
        success = archive_memory(memory_id) if parts[1] == "archive" else restore_memory(memory_id)
        console.print("[green]Status ingatan berhasil diperbarui.[/green]" if success else "[red]Ingatan tidak ditemukan atau statusnya sudah sesuai.[/red]")
        return

    if len(parts) == 2 and parts[1] == "show":
        show_saved_memories()
        return

    if len(parts) == 3 and parts[1] == "related":
        try:
            memory_id = int(parts[2])
        except ValueError:
            console.print("[red]ID harus berupa angka.[/red]")
            return
        related = memory_manager.find_related(memory_id)
        if not related:
            console.print("[dim]Belum ditemukan ingatan lain yang cukup terkait.[/dim]")
            return
        console.print(f"\n[bold cyan]Ingatan terkait dengan ID {memory_id}[/bold cyan]")
        for memory in related:
            terms = ", ".join(memory.get("_shared_terms", []))
            console.print(f"[cyan]ID {memory['id']}[/cyan] [{memory['category']}] {memory['content']}")
            console.print(f"  [dim]Kata terkait: {terms}[/dim]")
        console.print()
        return

    if len(parts) == 2 and parts[1] == "conflicts":
        conflicts = memory_manager.find_conflicts()
        if not conflicts:
            console.print("[green]Tidak ditemukan kandidat konflik dengan aturan pemeriksaan saat ini.[/green]")
            return
        console.print("\n[bold yellow]Kandidat Konflik Ingatan[/bold yellow]")
        console.print("[dim]Ini hanya indikasi otomatis dan perlu diperiksa manual.[/dim]")
        for item in conflicts:
            first, second = item["memory_a"], item["memory_b"]
            console.print(f"\n[cyan]ID {first['id']}[/cyan] [{first['category']}] {first['content']}")
            console.print(f"[cyan]ID {second['id']}[/cyan] [{second['category']}] {second['content']}")
            console.print(f"  [yellow]{item['reason']}[/yellow] Kata yang sama: {', '.join(item['shared_terms'])}")
        console.print()
        return

    if len(parts) in (2, 3) and parts[1] == "stale":
        days = 90
        if len(parts) == 3:
            try:
                days = int(parts[2])
            except ValueError:
                console.print("[red]Jumlah hari harus berupa angka.[/red]")
                return
        try:
            stale = memory_manager.find_stale(days)
        except ValueError as error:
            console.print(f"[red]{error}[/red]")
            return
        if not stale:
            console.print(f"[green]Tidak ada ingatan aktif yang memenuhi batas {days} hari.[/green]")
            return
        console.print(f"\n[bold yellow]Ingatan Tidak Aktif Selama ≥ {days} Hari[/bold yellow]")
        console.print("[dim]Tidak ada ingatan yang diubah. Tinjau sebelum mengarsipkan.[/dim]")
        for memory in stale:
            console.print(f"[cyan]ID {memory['id']}[/cyan] ({memory['_inactive_days']} hari) [{memory['category']}] {memory['content']}")
        console.print()
        return

    if len(parts) >= 3 and parts[1] == "context":
        query = " ".join(parts[2:])
        context = memory_manager.build_context(query)
        console.print("\n[bold cyan]Konteks Memori untuk Query[/bold cyan]")
        console.print(context)
        console.print()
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

            if success is True:
                console.print(
                    "[green]Pembaruan ingatan berhasil disetujui.[/green]"
                )
            elif success == "duplicate":
                console.print("[yellow]Usulan ditutup karena duplikat dari ingatan lain.[/yellow]")
            elif success == "unchanged":
                console.print("[yellow]Usulan tidak mengubah isi ingatan.[/yellow]")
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

            if success is True:
                console.print(
                    "[green]Ingatan berhasil disetujui.[/green]"
                )
            elif success == "duplicate":
                console.print("[yellow]Usulan ditutup karena duplikat dari ingatan tersimpan.[/yellow]")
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
        "/memory related ID\n"
        "/memory conflicts\n"
        "/memory stale [HARI]\n"
        "/memory context KATA\n"
        "/memory delete ID\n"
        "/memory updates\n"
        "/memory update approve ID\n"
        "/memory update reject ID\n"
        "/memory stats\n"
        "/memory detail ID\n"
        "/memory archive ID\n"
        "/memory archived\n"
        "/memory restore ID"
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

def show_sessions():
    sessions = list_sessions()

    if not sessions:
        console.print("[dim]Belum ada sesi percakapan.[/dim]")
        return

    console.print("\n[bold cyan]Daftar Sesi Percakapan[/bold cyan]")

    for session in sessions:
        console.print(
            f"[cyan]ID {session['id']}[/cyan] "
            f"{session['title']} "
            f"[dim]({session['updated_at']})[/dim]"
        )

    console.print()

def show_history(agent):
    history = [
        message for message in agent.messages
        if message["role"] in ("user", "assistant")
    ]

    if not history:
        console.print("[dim]Belum ada riwayat percakapan.[/dim]")
        return

    console.print(
        f"\n[bold cyan]Riwayat: {agent.current_session['title']}[/bold cyan]"
    )

    for message in history:
        if message["role"] == "user":
            console.print("\n[bold #3A8BEF]Kamu[/bold #3A8BEF]")
        else:
            console.print("\n[bold bright_cyan]Kriwil[/bold bright_cyan]")

        console.print(message["content"])

    console.print()

def handle_session_command(command, agent):
    parts = command.strip().split()

    if parts[0] == "/new":
        session = agent.new_session()

        console.print(
            f"\n[green]Sesi baru berhasil dibuat.[/green]"
        )
        console.print(
            f"ID: {session['id']} | Judul: {session['title']}\n"
        )
        return

    if parts[0] == "/sessions":
        show_sessions()
        return

    if parts[0] == "/history":
        show_history(agent)
        return

    if parts[0] == "/switch":
        if len(parts) != 2:
            console.print("[yellow]Gunakan: /switch ID[/yellow]")
            return

        try:
            session_id = int(parts[1])
        except ValueError:
            console.print("[red]ID sesi harus berupa angka.[/red]")
            return

        if agent.switch_session(session_id):
            console.print(
                f"\n[green]Berhasil berpindah ke sesi "
                f"{session_id}: {agent.current_session['title']}[/green]\n"
            )
        else:
            console.print("[red]Sesi tidak ditemukan.[/red]")

        return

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

            normalized_input = user_input.strip().lower()

            if normalized_input == "/exit":
                console.print(
                    "\n[dim]See you again![/dim]"
                )
                break

            if not user_input.strip():
                continue

            if normalized_input in ("/help", "help", "/?"):
                show_help()
                continue

            if normalized_input in ("/new", "/sessions", "/session", "/history") or normalized_input.startswith("/switch"):
                if normalized_input == "/session":
                    show_sessions()
                else:
                    handle_session_command(user_input, agent)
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

            if agent.last_memory_error:
                console.print(
                    "[yellow]Peringatan sistem memori: ekstraksi belum berhasil. "
                    "Percakapan tetap tersimpan, tetapi tidak ada usulan memori yang dibuat.[/yellow]"
                )
                console.print(f"[dim]{agent.last_memory_error}[/dim]\n")
            for warning in agent.last_memory_warnings:
                console.print(f"[yellow]Catatan memori: {warning}[/yellow]")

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
