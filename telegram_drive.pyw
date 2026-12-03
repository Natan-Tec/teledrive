"""Telegram Drive: usa as "Mensagens Salvas" do Telegram como um drive."""
import asyncio
import json
import os
import re
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

try:
    from telethon import TelegramClient, errors
    from telethon.tl.types import DocumentAttributeFilename
except ImportError:
    TelegramClient = None

TAG = "#tgdrive"
DATA = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "TelegramDrive")
CONFIG = os.path.join(DATA, "config.json")


# ---------- funções puras ----------
def make_caption(folder, name):
    return TAG + "\n" + json.dumps({"p": folder, "n": name}, ensure_ascii=False)


def parse_caption(text):
    if not text or not text.startswith(TAG + "\n"):
        return None
    try:
        d = json.loads(text.split("\n", 1)[1])
        return clean_folder(str(d["p"])), str(d["n"])
    except (ValueError, KeyError, TypeError):
        return None


def clean_folder(path):
    parts = [p.strip() for p in path.replace("\\", "/").split("/")]
    return "/".join(p for p in parts if p not in ("", ".", ".."))


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name, re.I):
        name = "_" + name
    return name or "arquivo"


def free_path(folder, name):
    base, ext = os.path.splitext(safe_name(name))
    path, i = os.path.join(folder, base + ext), 2
    while os.path.exists(path):
        path, i = os.path.join(folder, f"{base} ({i}){ext}"), i + 1
    return path


def human(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


class App:
    def __init__(self, root):
        self.root = root
        self.client = None
        self.files = {}        # id -> dict
        self.cwd = ""
        self.busy = False
        self.limit = 2000 * 1024 * 1024
        os.makedirs(DATA, exist_ok=True)
        try:
            with open(CONFIG, encoding="utf-8") as f:
                self.cfg = json.load(f)
        except (OSError, ValueError):
            self.cfg = {}
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.build_ui()
        root.after(100, self.start_login)

    # ---------- interface ----------
    def build_ui(self):
        self.root.title("Telegram Drive")
        self.root.geometry("820x520")
        bar = ttk.Frame(self.root, padding=6)
        bar.pack(fill="x")
        for text, cmd in (("⬆ Voltar", self.up), ("Nova pasta", self.new_folder),
                          ("Enviar", self.upload), ("Baixar", self.download),
                          ("Renomear", self.rename), ("Mover", self.move),
                          ("Excluir", self.delete), ("Atualizar", self.refresh)):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=2)
        top = ttk.Frame(self.root, padding=(8, 0))
        top.pack(fill="x")
        self.path_label = ttk.Label(top, text="/")
        self.path_label.pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.show())
        ttk.Entry(top, textvariable=self.search, width=28).pack(side="right")
        ttk.Label(top, text="Buscar:").pack(side="right", padx=4)
        self.tree = ttk.Treeview(self.root, columns=("size", "date"))
        for col, text, width in (("#0", "Nome", 480), ("size", "Tamanho", 100), ("date", "Data", 140)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width)
        self.tree.pack(fill="both", expand=True, padx=8, pady=6)
        self.tree.bind("<Double-1>", lambda e: self.open_item())
        self.progress = ttk.Progressbar(self.root, maximum=100)
        self.progress.pack(fill="x", padx=8)
        self.status = ttk.Label(self.root, text="Conectando...", padding=6)
        self.status.pack(fill="x")

    def ui(self, func, *args):
        self.root.after(0, func, *args)

    def say(self, text):
        self.ui(lambda: self.status.config(text=text))

    def run(self, coro):
        """Executa uma operação por vez na thread do Telegram."""
        if self.busy:
            coro.close()
            messagebox.showinfo("Aguarde", "Espere a operação atual terminar.")
            return
        self.busy = True

        def done(future):
            self.busy = False
            err = future.exception()
            if err:
                self.say("Erro")
                self.ui(messagebox.showerror, "Erro", f"{type(err).__name__}: {err}")
            self.ui(self.show)

        asyncio.run_coroutine_threadsafe(coro, self.loop).add_done_callback(done)

    def ask(self, prompt, secret=False):
        """Pergunta algo ao usuário a partir da thread do Telegram."""
        result, event = [None], threading.Event()

        def dialog():
            result[0] = simpledialog.askstring("Telegram", prompt, parent=self.root,
                                               show="*" if secret else None)
            event.set()

        self.ui(dialog)
        event.wait()
        if not result[0]:
            raise RuntimeError("Login cancelado. Clique em Atualizar para tentar de novo.")
        return result[0].strip()

    # ---------- login e lista ----------
    def start_login(self):
        if TelegramClient is None:
            messagebox.showerror("Falta instalar", "Execute o instalar.bat antes de abrir o app.")
            self.root.destroy()
            return
        self.run(self.connect())

    async def connect(self):
        if not self.cfg.get("api_id"):
            api_id = self.ask("api_id (pegue em my.telegram.org > API development tools):")
            if not api_id.isdigit():
                raise RuntimeError("O api_id tem apenas números.")
            api_hash = self.ask("api_hash:")
            self.cfg.update(api_id=int(api_id), api_hash=api_hash)
            self.save_cfg()
        if self.client is None:
            self.client = TelegramClient(os.path.join(DATA, "sessao"),
                                         self.cfg["api_id"], self.cfg["api_hash"])
        await self.client.connect()
        if not await self.client.is_user_authorized():
            phone = self.ask("Seu número com +55 e DDD:")
            await self.client.send_code_request(phone)
            code = self.ask("Código que chegou no Telegram:")
            try:
                await self.client.sign_in(phone, code)
            except errors.SessionPasswordNeededError:
                await self.client.sign_in(password=self.ask("Senha de duas etapas:", True))
        me = await self.client.get_me()
        if getattr(me, "premium", False):
            self.limit = 4000 * 1024 * 1024
        await self.load()

    async def load(self):
        self.say("Lendo arquivos...")
        files = {}
        async for msg in self.client.iter_messages("me", search=TAG):
            info = parse_caption(msg.message)
            if info and msg.file:
                files[msg.id] = {"folder": info[0], "name": info[1], "size": msg.file.size,
                                 "date": msg.date.astimezone().strftime("%d/%m/%Y %H:%M"), "msg": msg}
        self.files = files
        total = sum(f["size"] for f in files.values())
        self.say(f"{len(files)} arquivo(s), {human(total)}")

    def refresh(self):
        self.run(self.load() if self.client and self.client.is_connected() and not self.status.cget("text") == "Erro"
                 else self.connect())

    def save_cfg(self):
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f)

    # ---------- pastas ----------
    def all_folders(self):
        found = set()
        for path in [f["folder"] for f in self.files.values()] + self.cfg.get("folders", []):
            parts = path.split("/") if path else []
            for i in range(len(parts)):
                found.add("/".join(parts[: i + 1]))
        return found

    def show(self):
        self.tree.delete(*self.tree.get_children())
        self.path_label.config(text="/" + self.cwd)
        term = self.search.get().lower()
        if not term:
            for folder in sorted(self.all_folders(), key=str.lower):
                parent, _, name = folder.rpartition("/")
                if parent == self.cwd:
                    self.tree.insert("", "end", iid="d:" + folder, text="📁 " + name)
        for mid, f in sorted(self.files.items(), key=lambda x: x[1]["name"].lower()):
            if (term in f["name"].lower()) if term else f["folder"] == self.cwd:
                label = f"{f['folder']}/{f['name']}".lstrip("/") if term else f["name"]
                self.tree.insert("", "end", iid=f"f:{mid}", text="📄 " + label,
                                 values=(human(f["size"]), f["date"]))

    def selected_files(self):
        ids = [int(i[2:]) for i in self.tree.selection() if i.startswith("f:")]
        if not ids:
            messagebox.showinfo("Telegram Drive", "Selecione ao menos um arquivo.")
        return ids

    def open_item(self):
        sel = self.tree.selection()
        if sel and sel[0].startswith("d:"):
            self.cwd = sel[0][2:]
            self.show()
        elif sel:
            self.download()

    def up(self):
        self.cwd = self.cwd.rpartition("/")[0]
        self.show()

    def new_folder(self):
        name = simpledialog.askstring("Nova pasta", "Nome da pasta:", parent=self.root)
        name = clean_folder(name or "")
        if name:
            self.cfg.setdefault("folders", []).append(f"{self.cwd}/{name}".strip("/"))
            self.save_cfg()
            self.show()

    # ---------- operações ----------
    def percent(self, done, total):
        value = done * 100 / total if total else 0
        self.ui(lambda: self.progress.config(value=value))

    def ready(self):
        if self.client and self.client.is_connected():
            return True
        messagebox.showinfo("Telegram Drive", "Ainda não conectado. Clique em Atualizar.")
        return False

    def upload(self):
        if not self.ready() or self.busy:
            return
        paths = filedialog.askopenfilenames(title="Enviar arquivos")
        if paths:
            self.run(self.do_upload(paths, self.cwd))

    async def do_upload(self, paths, folder):
        skipped = []
        for i, path in enumerate(paths, 1):
            name, size = os.path.basename(path), os.path.getsize(path)
            caption = make_caption(folder, name)
            if size == 0 or size > self.limit or len(caption) > 1024:
                skipped.append(name)
                continue
            self.say(f"Enviando {i}/{len(paths)}: {name}")
            await self.client.send_file("me", path, caption=caption, force_document=True,
                                        parse_mode=None, attributes=[DocumentAttributeFilename(name)],
                                        progress_callback=self.percent)
        await self.load()
        if skipped:
            self.ui(messagebox.showwarning, "Não enviados",
                    "Vazios, grandes demais ou com nome muito longo:\n" + "\n".join(skipped))

    def download(self):
        if not self.ready() or self.busy:
            return
        ids = self.selected_files()
        dest = filedialog.askdirectory(title="Salvar em") if ids else ""
        if dest:
            self.run(self.do_download([self.files[i] for i in ids], dest))

    async def do_download(self, items, dest):
        for i, f in enumerate(items, 1):
            self.say(f"Baixando {i}/{len(items)}: {f['name']}")
            final = free_path(dest, f["name"])
            part = final + ".parcial"
            await self.client.download_media(f["msg"], part, progress_callback=self.percent)
            os.replace(part, final)
        self.say("Download concluído")

    async def edit(self, changes):
        for mid, folder, name in changes:
            await self.client.edit_message("me", mid, make_caption(folder, name), parse_mode=None)
        await self.load()

    def rename(self):
        if not self.ready() or self.busy:
            return
        ids = self.selected_files()
        if ids:
            f = self.files[ids[0]]
            name = simpledialog.askstring("Renomear", "Novo nome:", initialvalue=f["name"], parent=self.root)
            if name and name.strip():
                self.run(self.edit([(ids[0], f["folder"], name.strip())]))

    def move(self):
        if not self.ready() or self.busy:
            return
        ids = self.selected_files()
        if ids:
            folder = simpledialog.askstring("Mover", "Pasta de destino (vazio = raiz):",
                                            initialvalue=self.cwd, parent=self.root)
            if folder is not None:
                folder = clean_folder(folder)
                self.run(self.edit([(i, folder, self.files[i]["name"]) for i in ids]))

    def delete(self):
        if not self.ready() or self.busy:
            return
        ids = self.selected_files()
        if ids and messagebox.askyesno("Excluir", f"Apagar {len(ids)} arquivo(s) do Telegram? Não dá para desfazer."):
            self.run(self.do_delete(ids))

    async def do_delete(self, ids):
        await self.client.delete_messages("me", ids)
        await self.load()


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
