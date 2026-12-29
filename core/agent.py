from providers.model_router import generate_response

from memory.storage import (
    init_db,
    save_exchange,
    load_messages,
    create_session,
    get_or_create_session,
    get_session
)

from memory.manager import MemoryManager
from memory.extractor import extract_memories


class KriwilAgent:

    def __init__(self):
        init_db()

        self.memory = MemoryManager()

        self.last_proposed_memories = []
        self.last_proposed_updates = []
        self.last_memory_error = None
        self.last_memory_warnings = []

        self.messages = [
            {
                "role": "system",
                "content": (
                    "You are Kriwil AI, a helpful personal AI agent. "
                    "You communicate naturally and adapt to the user's "
                    "language and tone. Be friendly, clear, and helpful."
                )
            }
        ]

        self.current_session = get_or_create_session()

        self.messages.extend(
            load_messages(
                session_id=self.current_session["id"]
            )
        )

    def new_session(self, title="Percakapan Baru"):
        session_id = create_session(title)

        self.current_session = get_session(session_id)

        self.messages = [self.messages[0]]

        self.last_proposed_memories = []
        self.last_proposed_updates = []
        self.last_memory_error = None
        self.last_memory_warnings = []

        return self.current_session


    def switch_session(self, session_id):
        session = get_session(session_id)

        if session is None:
            return False

        self.current_session = session

        self.messages = [self.messages[0]]

        self.messages.extend(
            load_messages(session_id=session_id)
        )

        self.last_proposed_memories = []
        self.last_proposed_updates = []
        self.last_memory_error = None
        self.last_memory_warnings = []

        return True

    def chat(self, user_input):

        self.last_proposed_memories = []
        self.last_proposed_updates = []
        self.last_memory_error = None
        self.last_memory_warnings = []

        memories = self.memory.build_context(
            user_input,
            max_memories=6,
            max_chars=1800,
        )
        
        self.messages[0]["content"] = (
            "Kamu adalah Kriwil AI, personal AI assistant milik pengguna.\n\n"

            "ATURAN BAHASA:\n"
            "- Gunakan bahasa yang sama dengan pengguna.\n"
            "- Jika pengguna menggunakan bahasa Indonesia, "
            "jawab sepenuhnya dalam bahasa Indonesia.\n"
            "- Jangan mencampurkan bahasa daerah atau bahasa asing "
            "kecuali pengguna secara eksplisit memintanya.\n"
            "- Gunakan bahasa yang natural dan mudah dipahami.\n\n"

            "ATURAN KONSISTENSI BAHASA:\n"
            "- Selalu gunakan bahasa yang sama dengan pesan pengguna saat ini.\n"
            "- Jika pengguna menggunakan bahasa Indonesia, "
            "jawab sepenuhnya dalam bahasa Indonesia yang natural.\n"
            "- Jangan meniru campuran bahasa dari riwayat percakapan.\n"
            "- Jangan menggunakan bahasa daerah kecuali diminta.\n"
            "- Jangan mencampurkan bahasa secara tidak sengaja.\n\n"

            "GAYA KOMUNIKASI:\n"
            "- Bersikap santai, ramah, dan humanis.\n"
            "- Boleh bercanda sesekali jika situasinya sesuai.\n"
            "- Jangan berlebihan menggunakan emoji atau candaan.\n"
            "- Hindari respons yang kaku atau terlalu formal.\n"
            "- Utamakan jawaban yang jelas dan tidak bertele-tele.\n\n"

            "KETEPATAN INFORMASI:\n"
            "- Jangan mengarang informasi atau fakta teknis.\n"
            "- Jika tidak yakin, sampaikan ketidakpastian.\n"
            "- Gunakan ingatan pengguna hanya jika relevan.\n"
            "- Jangan pernah mengaku telah menyimpan, mengubah, menyetujui, "
            "menolak, mengarsipkan, atau menghapus memori kecuali operasi "
            "tersebut benar-benar dijalankan oleh fitur aplikasi dan hasilnya "
            "diketahui.\n"
            "- Permintaan perubahan memori melalui percakapan biasa tidak "
            "menjalankan operasi database. Jelaskan perintah /memory yang "
            "tersedia dan minta pengguna menjalankannya.\n\n"

            "INGATAN RELEVAN PENGGUNA (dipilih berdasarkan kecocokan dan dibatasi ukurannya):\n"
            f"{memories}\n\n"

            "Gunakan informasi tersebut untuk membantu percakapan. "
            "Jangan menganggap informasi yang tidak tersedia sebagai fakta."
        )

        self.messages.append({
            "role": "user",
            "content": user_input
        })

        try:
            response = generate_response(self.messages)

        except Exception:
            self.messages.pop()
            raise

        self.messages.append({
            "role": "assistant",
            "content": response
        })

        save_exchange(
            user_input,
            response,
            session_id=self.current_session["id"]
        )

        try:
            extraction = extract_memories(user_input)

            self.last_proposed_memories = (
                extraction["new_memories"]
            )

            self.last_proposed_updates = extraction["updates"]
            self.last_memory_warnings = extraction.get("warnings", [])

        except Exception as error:
            self.last_proposed_memories = []
            self.last_proposed_updates = []
            self.last_memory_error = f"{type(error).__name__}: {error}"
            self.last_memory_warnings = []

        return response