"""
Ashuna AI Ticket Bot - Bot Discord Sistem Ticket dengan kepribadian Ashuna
============================================================================
Bot ticket yang dijaga oleh Ashuna, karakter AI anime perempuan yang ceria,
imut, dan ramah. Berbahasa Indonesia, outfit Korean style.

Fitur:
1. /setup-ticket (admin saja) - kirim panel ticket bergaya Ashuna ke satu channel pilihan (isi opsi channel, atau kosongkan = channel ini); setup ulang akan memindahkan panel dan menghapus panel lama
2. Kategori ticket: Bantuan, Laporan, Pembelian, Lainnya (tombol)
3. Channel ticket pribadi - hanya pemilik ticket + staff yang bisa lihat
4. Ashuna menyambut user di dalam ticket dan menjawab pertanyaan dulu
   (OpenAI kalau OPENAI_API_KEY diisi, kalau tidak pakai jawaban dari
   faq.json + persona.json, gratis tanpa API key)
5. Tutup ticket + simpan transkrip .txt di transcripts/ dan kirim ke channel
   riwayat yang diatur lewat /set-log-channel (atau env LOG_CHANNEL_ID)
   (tombol Tutup Ticket atau /tutup)
6. /tambah @user - tambahkan orang ke ticket (staff saja)
7. /tanya <pertanyaan> - tanya apa saja ke Ashuna
8. /ashuna - kartu perkenalan Ashuna
9. /ai on|off - nyalakan/matikan AI di ticket (staff saja)
10. Mention bot - Ashuna menyapa singkat dan mengarahkan ke panel ticket
11. /qris & /bayar - tampilkan kode QR pembayaran (QRIS) server
12. /set-qris (admin saja) - ganti QR pembayaran: lampiran gambar atau URL,
    tersimpan di qris_config.json; /hapus-qris (admin saja) untuk menghapusnya
13. Bintang rating - setelah ticket ditutup, pemilik ticket menerima DM
    Ashuna dengan 5 tombol bintang; rating tersimpan di ratings.json
    (bisa tambah komentar lewat modal). /bintang untuk menilai ticket
    terakhir yang terlewat
14. /riwayat-bintang (staff saja) - riwayat rating + rata-rata;
    /rating-saya - riwayat rating sendiri;
    /top-staff (staff saja) - leaderboard rata-rata bintang per staff

Bot ini BARU dan TERPISAH dari bot ticket lama (discord-ticket-bot) dan
bot chat Ashuna (ashuna-ai-discord-bot). Buat aplikasi Discord BARU
bernama "Ashuna AI Ticket Bot" di
https://discord.com/developers/applications - jangan pakai token bot lain.

Cara jalan:
  pip install -r requirements.txt
  cp .env.example .env   (lalu isi DISCORD_TOKEN)
  python main.py

Aktifkan Privileged Intents: Server Members + Message Content.
Invite bot dengan scope bot + applications.commands, permission
Administrator (atau minimal: Manage Channels, Send Messages,
Read Message History).
"""
import asyncio
import json
import os
import random
import urllib.parse
import uuid
from datetime import datetime, timezone

import aiohttp
import discord
from discord.ext import commands
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
STAFF_ROLE_ID = int(os.getenv("STAFF_ROLE_ID", "0") or 0)
TICKET_CATEGORY_ID = int(os.getenv("TICKET_CATEGORY_ID", "0") or 0)
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0") or 0)
GUILD_ID = int(os.getenv("GUILD_ID", "0") or 0)
QRIS_IMAGE_URL = os.getenv("QRIS_IMAGE_URL", "").strip()

MAX_REPLY_LEN = 1900  # batas aman di bawah limit Discord (2000 karakter)

# --- File data ---
RATINGS_FILE = "ratings.json"
CLOSED_FILE = "closed_tickets.json"
QRIS_CONFIG_FILE = "qris_config.json"
QRIS_FILE = "qris.png"
PANEL_CONFIG_FILE = "panel_config.json"
LOG_CONFIG_FILE = "log_config.json"


def _muat_list_json(path: str) -> list:
    """Baca file JSON berisi list; kalau tidak ada/rusak, kembalikan []."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _simpan_list_json(path: str, data: list) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _sekarang_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- Konfigurasi QRIS ---
def muat_config_qris() -> dict:
    """Config QR aktif: {"type": "file"|"url"|"none", "value": str, ...}."""
    try:
        with open(QRIS_CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("type") in ("file", "url", "none"):
            return data
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return {"type": "none", "value": ""}


def simpan_config_qris(config: dict) -> None:
    with open(QRIS_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


# --- Konfigurasi panel ticket (satu channel) ---
def muat_config_panel() -> dict:
    """Config panel per server: {guild_id: {"channel_id": int, "message_id": int}}."""
    try:
        with open(PANEL_CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def simpan_config_panel(config: dict) -> None:
    with open(PANEL_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


# --- Konfigurasi channel riwayat (log transkrip) ---
def muat_config_log() -> dict:
    """Config channel riwayat per server: {guild_id: {"channel_id": int}}."""
    try:
        with open(LOG_CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def simpan_config_log(config: dict) -> None:
    with open(LOG_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def channel_log_aktif(guild: discord.Guild | None) -> discord.TextChannel | None:
    """Channel riwayat aktif: config /set-log-channel dulu, lalu env LOG_CHANNEL_ID."""
    if guild is None:
        return None
    config = muat_config_log()
    entri = config.get(str(guild.id))
    if entri and entri.get("channel_id"):
        ch = guild.get_channel(entri["channel_id"])
        if ch:
            return ch
    if LOG_CHANNEL_ID:
        return guild.get_channel(LOG_CHANNEL_ID)
    return None


def sumber_qris_aktif() -> tuple[str | None, str | None]:
    """Kembalikan ("file", path) / ("url", url) / (None, None) untuk QR aktif.

    Urutan: config /set-qris dulu, lalu file qris.png, lalu env QRIS_IMAGE_URL.
    """
    config = muat_config_qris()
    if config["type"] == "file" and os.path.exists(QRIS_FILE):
        return "file", QRIS_FILE
    if config["type"] == "url" and config["value"].startswith("http"):
        return "url", config["value"]
    if os.path.exists(QRIS_FILE):
        return "file", QRIS_FILE
    if QRIS_IMAGE_URL.startswith("http"):
        return "url", QRIS_IMAGE_URL
    return None, None


def embed_qris() -> tuple[discord.Embed, discord.File | None]:
    """Embed QR pembayaran + file lampiran (kalau sumbernya file lokal)."""
    jenis, nilai = sumber_qris_aktif()
    if jenis == "file":
        embed = discord.Embed(
            title="💳 Pembayaran — Scan QRIS",
            description=(
                "Scan kode QR di bawah ini dengan aplikasi pembayaran apa pun "
                "yang mendukung QRIS (GoPay, OVO, DANA, m-banking, dll)~\n\n"
                "Setelah bayar, kirim bukti pembayarannya di ticket kamu ya, "
                "nanti staff yang mengeceknya! ♡"
            ),
            color=discord.Color.gold(),
        )
        embed.set_image(url="attachment://qris.png")
        embed.set_footer(text="Ashuna AI Ticket Bot • Pembayaran QRIS")
        return embed, discord.File(nilai, filename="qris.png")
    if jenis == "url":
        embed = discord.Embed(
            title="💳 Pembayaran — Scan QRIS",
            description=(
                "Scan kode QR di bawah ini dengan aplikasi pembayaran apa pun "
                "yang mendukung QRIS (GoPay, OVO, DANA, m-banking, dll)~\n\n"
                "Setelah bayar, kirim bukti pembayarannya di ticket kamu ya, "
                "nanti staff yang mengeceknya! ♡"
            ),
            color=discord.Color.gold(),
        )
        embed.set_image(url=nilai)
        embed.set_footer(text="Ashuna AI Ticket Bot • Pembayaran QRIS")
        return embed, None
    embed = discord.Embed(
        title="💳 Pembayaran — QR Belum Dipasang",
        description=(
            "Hmm, kode QR pembayarannya belum dipasang oleh pemilik server~ (´• ω •`)\n\n"
            "**Untuk admin/owner:**\n"
            "• Jalankan `/set-qris` lalu lampirkan gambar QRIS kamu, atau isi URL gambarnya\n"
            "• Atau letakkan file gambar bernama `qris.png` di folder bot,\n"
            "  atau isi `QRIS_IMAGE_URL` di file `.env`\n\n"
            "Setelah itu, `/qris` akan menampilkan QR yang asli. ♡"
        ),
        color=discord.Color.light_grey(),
    )
    embed.set_footer(text="Ashuna AI Ticket Bot • Pembayaran QRIS")
    return embed, None


# --- Rating bintang ---
def simpan_rating(entry: dict) -> dict:
    """Tambahkan satu rating ke ratings.json, kembalikan entry (dengan id)."""
    entry.setdefault("id", uuid.uuid4().hex[:8])
    entry.setdefault("created_at", _sekarang_iso())
    data = _muat_list_json(RATINGS_FILE)
    data.append(entry)
    _simpan_list_json(RATINGS_FILE, data)
    return entry


def cari_rating(rating_id: str) -> dict | None:
    for r in _muat_list_json(RATINGS_FILE):
        if r.get("id") == rating_id:
            return r
    return None


def perbarui_komentar_rating(rating_id: str, komentar: str) -> bool:
    data = _muat_list_json(RATINGS_FILE)
    for r in data:
        if r.get("id") == rating_id:
            r["comment"] = komentar
            _simpan_list_json(RATINGS_FILE, data)
            return True
    return False


def sudah_dinilai(channel_id: int, user_id: int) -> bool:
    for r in _muat_list_json(RATINGS_FILE):
        if r.get("channel_id") == channel_id and r.get("user_id") == user_id:
            return True
    return False


def format_bintang(n: int) -> str:
    return "⭐" * n + "☆" * (5 - n)


def embed_riwayat_rating(judul: str, daftar: list, rata: float | None) -> discord.Embed:
    embed = discord.Embed(title=judul, color=discord.Color.gold())
    if rata is not None:
        embed.description = (
            f"**Total:** {len(daftar)} rating • **Rata-rata:** {rata:.1f} / 5.0 {format_bintang(round(rata))}"
        )
    if not daftar:
        embed.add_field(name="Belum ada rating", value="Belum ada yang memberi bintang~", inline=False)
        return embed
    baris = []
    for r in daftar[-10:][::-1]:
        tanggal = (r.get("created_at") or "")[:10]
        baris.append(
            f"{format_bintang(r['stars'])} **{r.get('user_name', '?')}** "
            f"— #{r.get('channel_name', '?')} ({r.get('category', '?')}) • {tanggal}"
            + (f"\n  💬 _{r['comment']}_" if r.get("comment") else "")
        )
    embed.add_field(name="Rating Terbaru", value="\n".join(baris), inline=False)
    return embed

# --- Muat persona & FAQ ---
with open("persona.json", encoding="utf-8") as f:
    PERSONA = json.load(f)

with open("faq.json", encoding="utf-8") as f:
    FAQ = json.load(f)

SYSTEM_PROMPT = PERSONA["system_prompt"]
FALLBACK = PERSONA["fallback"]
TICKET_GREETINGS = PERSONA.get("ticket_greetings", [])
TICKET_CLOSINGS = PERSONA.get("ticket_closings", [])

# channel_id -> {"owner_id": int, "category": str, "staff_replied": bool,
#                "staff_id": int | None, "ai_on": bool, "history": [str]}
tickets: dict[int, dict] = {}


# --- AI Ashuna ---
def jawaban_faq(pesan: str) -> str | None:
    """Cocokkan kata kunci dari faq.json (jawaban khusus ticket)."""
    teks = pesan.lower()
    skor_terbaik, jawaban_terbaik = 0, None
    for item in FAQ:
        skor = sum(1 for kw in item.get("keywords", []) if kw.lower() in teks)
        if skor > skor_terbaik:
            skor_terbaik, jawaban_terbaik = skor, item.get("answer")
    return jawaban_terbaik if skor_terbaik > 0 else None


ATURAN_FALLBACK = [
    (["halo", "hai", "hi", "hello", "pagi", "siang", "sore", "malam", "annyeong", "selamat"], "greetings"),
    (["apa kabar", "kabar", "gimana kabar", "bagaimana kabar"], "how_are_you"),
    (["terima kasih", "makasih", "thanks", "thank you", "arigato"], "thanks"),
    (["dadah", "bye", "selamat tinggal", "sampai jumpa", "daag"], "bye"),
    (["siapa kamu", "kamu siapa", "nama kamu", "namamu", "siapa ashuna"], "about_me"),
    (["siapa yang buat", "siapa penciptamu", "yang membuatmu", "yang menciptakanmu", "dibuat oleh"], "who_created_you"),
    (["sedih", "galau", "menangis", "kecewa", "patah hati", "capek", "lelah", "stress", "stres", "bosan banget"], "sad"),
    (["senang", "bahagia", "gembira", "seru", "asik", "lucu banget"], "happy"),
    (["kpop", "k-pop", "lagu korea", "korean", "idol", "bias"], "kpop"),
    (["anime", "manga", "otaku"], "anime"),
    (["makan", "bibimbap", "tteokbokki", "kimchi", "boba", "lapar"], "food"),
    (["sayang", "cinta", "suka kamu", "cantik"], "love"),
    (["lagi apa", "sedang apa", "ngapain"], "what_doing"),
    (["bisa bantu", "tolong", "bantuan", "help", "kamu bisa apa"], "help"),
]


def jawaban_persona(pesan: str) -> str:
    """Jawaban fallback dari persona.json berdasarkan kata kunci."""
    teks = pesan.lower()
    for kata_kunci, kategori in ATURAN_FALLBACK:
        if any(k in teks for k in kata_kunci):
            return random.choice(FALLBACK[kategori])
    return random.choice(FALLBACK["default"])


def jawaban_sederhana(pesan: str) -> str:
    """Tanpa OpenAI: FAQ ticket dulu, lalu persona Ashuna."""
    jawaban = jawaban_faq(pesan)
    if jawaban:
        return jawaban
    return jawaban_persona(pesan)


async def jawaban_openai(pesan: str, riwayat: list[str], konteks_ticket: str = "") -> str:
    """Pakai OpenAI kalau API key tersedia, kalau gagal balik ke fallback."""
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=OPENAI_API_KEY)
        system = SYSTEM_PROMPT
        if konteks_ticket:
            system += (
                "\nKamu sedang membantu di dalam sebuah ticket support Discord. "
                f"Kategori ticket ini: {konteks_ticket}. "
                "Bantu masalah pengguna dengan ramah dan singkat. "
                "Kalau masalahnya butuh staff manusia, katakan staff akan segera membantu."
            )
        messages = [{"role": "system", "content": system}]
        for r in riwayat[-6:]:
            messages.append({"role": "user", "content": r})
        messages.append({"role": "user", "content": pesan})
        resp = await client.chat.completions.create(
            model=OPENAI_MODEL, messages=messages, max_tokens=400, temperature=0.8
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        print(f"[OpenAI gagal, pakai fallback] {e}")
        return jawaban_sederhana(pesan)


async def jawab_ashuna(pesan: str, riwayat: list[str], konteks_ticket: str = "") -> str:
    if OPENAI_API_KEY:
        jawaban = await jawaban_openai(pesan, riwayat, konteks_ticket)
    else:
        jawaban = jawaban_sederhana(pesan)
    return jawaban[:MAX_REPLY_LEN]


# --- Bot ---
intents = discord.Intents.default()
intents.members = True
intents.message_content = True

# Proxy (khusus saat bot dijalankan di lingkungan yang mewajibkan egress
# proxy, misalnya VM ini lewat HTTPS_PROXY). Kalau tidak ada proxy di
# environment, bot jalan normal tanpa proxy seperti biasa.
_proxy_url = os.getenv("DISCORD_PROXY", "") or os.getenv("HTTPS_PROXY", "") or os.getenv("https_proxy", "")
_proxy_auth = None
if _proxy_url:
    _parsed = urllib.parse.urlparse(_proxy_url)
    if _parsed.username:
        _proxy_auth = aiohttp.BasicAuth(
            urllib.parse.unquote(_parsed.username),
            urllib.parse.unquote(_parsed.password or ""),
        )
        _hostport = _parsed.hostname or ""
        if _parsed.port:
            _hostport += f":{_parsed.port}"
        _proxy_url = urllib.parse.urlunparse(_parsed._replace(netloc=_hostport))
    bot = commands.Bot(command_prefix="!", intents=intents, proxy=_proxy_url, proxy_auth=_proxy_auth)
else:
    bot = commands.Bot(command_prefix="!", intents=intents)


def is_staff(member: discord.Member) -> bool:
    if member.guild_permissions.administrator:
        return True
    if STAFF_ROLE_ID and any(r.id == STAFF_ROLE_ID for r in member.roles):
        return True
    return False


async def buat_transkrip(channel: discord.TextChannel) -> str:
    os.makedirs("transcripts", exist_ok=True)
    nama = f"transcripts/{channel.name}-{channel.id}.txt"
    baris = [f"Transkrip #{channel.name} ({channel.id}) - {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}", ""]
    async for m in channel.history(limit=500, oldest_first=True):
        baris.append(f"[{m.created_at:%Y-%m-%d %H:%M}] {m.author}: {m.content}")
        for a in m.attachments:
            baris.append(f"  [lampiran] {a.url}")
    with open(nama, "w", encoding="utf-8") as f:
        f.write("\n".join(baris))
    return nama


async def tutup_ticket(channel: discord.TextChannel):
    if channel is None:
        return
    data = tickets.pop(channel.id, None)
    penutup = random.choice(TICKET_CLOSINGS) if TICKET_CLOSINGS else "Ticket ditutup. Terima kasih!"
    if data:
        # Catat ticket yang ditutup (dipakai /bintang & riwayat staff)
        tertutup = _muat_list_json(CLOSED_FILE)
        tertutup.append({
            "channel_id": channel.id,
            "channel_name": channel.name,
            "owner_id": data["owner_id"],
            "category": data.get("category", "?"),
            "staff_id": data.get("staff_id"),
            "closed_at": _sekarang_iso(),
        })
        _simpan_list_json(CLOSED_FILE, tertutup)
    try:
        path = await buat_transkrip(channel)
        log = channel_log_aktif(channel.guild)
        if log:
            info = f"Ticket ditutup: **#{channel.name}**"
            if data:
                info += f"\n👤 Pemilik: <@{data['owner_id']}> • 📂 Kategori: {data.get('category', '?')}"
                if data.get("staff_id"):
                    info += f" • 🛡️ Staff: <@{data['staff_id']}>"
            await log.send(info, file=discord.File(path))
        if data:
            try:
                owner = await channel.guild.fetch_member(data["owner_id"])
                await owner.send(f"{penutup}\nTicket kamu **#{channel.name}** sudah ditutup. Terima kasih! ♡")
                # Minta rating bintang lewat DM
                if not sudah_dinilai(channel.id, data["owner_id"]):
                    data["channel_name"] = channel.name
                    embed = discord.Embed(
                        title="⭐ Bagaimana pelayanan Ashuna & staff?",
                        description=(
                            f"Ticket **#{channel.name}** ({data.get('category', '?')}) sudah selesai~ "
                            "Boleh minta bintang untuk pelayanan kami? "
                            "Klik salah satu bintang di bawah ya, bantuannya sangat berarti! ♡"
                        ),
                        color=discord.Color.gold(),
                    )
                    embed.set_footer(text="Ashuna AI Ticket Bot • Rating kamu membantu kami jadi lebih baik!")
                    await owner.send(embed=embed, view=BintangView(channel.id, data))
            except Exception:
                pass
    except Exception as e:
        print(f"[transkrip gagal] {e}")
    try:
        await channel.send(f"🌙 {penutup}")
    except Exception:
        pass
    await asyncio.sleep(3)
    try:
        await channel.delete(reason="Ticket ditutup")
    except Exception as e:
        print(f"[hapus channel gagal] {e}")


# ---------- Rating bintang ----------
class KomentarRatingModal(discord.ui.Modal):
    def __init__(self, rating_id: str):
        super().__init__(title="Komentar untuk Ashuna & Staff", timeout=300)
        self.rating_id = rating_id
        self.komentar = discord.ui.TextInput(
            label="Komentar (boleh dikosongkan)",
            placeholder="Ceritakan pengalamanmu... atau kosongkan saja~",
            required=False, max_length=300, style=discord.TextStyle.paragraph,
        )
        self.add_item(self.komentar)

    async def on_submit(self, interaction: discord.Interaction):
        teks = str(self.komentar.value or "").strip()
        if teks:
            perbarui_komentar_rating(self.rating_id, teks)
            await interaction.response.send_message(
                "Komentarmu tersimpan~ Terima kasih sudah berbagi! ♡", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "Tidak apa-apa, tidak ada komentar juga tidak masalah~ ♡", ephemeral=True
            )


class TambahKomentarView(discord.ui.View):
    def __init__(self, rating_id: str):
        super().__init__(timeout=900)
        self.rating_id = rating_id

    @discord.ui.button(label="💬 Tambah Komentar", style=discord.ButtonStyle.secondary)
    async def tambah(self, interaction, button):
        await interaction.response.send_modal(KomentarRatingModal(self.rating_id))


class BintangView(discord.ui.View):
    """5 tombol bintang untuk menilai ticket yang baru ditutup."""
    def __init__(self, channel_id: int, data: dict):
        super().__init__(timeout=86400)  # tombol aktif 24 jam
        self.channel_id = channel_id
        self.data = data

    async def _nilai(self, interaction: discord.Interaction, bintang: int):
        if interaction.user.id != self.data["owner_id"]:
            await interaction.response.send_message(
                "Rating ini hanya untuk pemilik ticket-nya ya~", ephemeral=True
            )
            return
        if sudah_dinilai(self.channel_id, interaction.user.id):
            await interaction.response.send_message(
                "Kamu sudah memberi rating untuk ticket ini, terima kasih! ♡", ephemeral=True
            )
            return
        entry = simpan_rating({
            "channel_id": self.channel_id,
            "channel_name": self.data.get("channel_name", "?"),
            "owner_id": interaction.user.id,
            "user_id": interaction.user.id,
            "user_name": interaction.user.display_name,
            "category": self.data.get("category", "?"),
            "staff_id": self.data.get("staff_id"),
            "stars": bintang,
            "comment": "",
        })
        for item in self.children:
            item.disabled = True
        embed = discord.Embed(
            title="⭐ Terima kasih atas ratingmu!",
            description=(
                f"Kamu memberi **{bintang} / 5** {format_bintang(bintang)} "
                f"untuk ticket **#{self.data.get('channel_name', '?')}**. "
                "Ashuna dan staff sangat menghargainya! ♡"
            ),
            color=discord.Color.gold(),
        )
        await interaction.response.edit_message(embed=embed, view=self)
        await interaction.followup.send(
            "Mau menambahkan komentar juga? Boleh banget, tapi boleh juga dilewati~",
            view=TambahKomentarView(entry["id"]),
            ephemeral=True,
        )

    @discord.ui.button(label="⭐ 1", style=discord.ButtonStyle.secondary, custom_id="ashuna_rate_1")
    async def b1(self, interaction, button):
        await self._nilai(interaction, 1)

    @discord.ui.button(label="⭐ 2", style=discord.ButtonStyle.secondary, custom_id="ashuna_rate_2")
    async def b2(self, interaction, button):
        await self._nilai(interaction, 2)

    @discord.ui.button(label="⭐ 3", style=discord.ButtonStyle.secondary, custom_id="ashuna_rate_3")
    async def b3(self, interaction, button):
        await self._nilai(interaction, 3)

    @discord.ui.button(label="⭐ 4", style=discord.ButtonStyle.secondary, custom_id="ashuna_rate_4")
    async def b4(self, interaction, button):
        await self._nilai(interaction, 4)

    @discord.ui.button(label="⭐ 5", style=discord.ButtonStyle.secondary, custom_id="ashuna_rate_5")
    async def b5(self, interaction, button):
        await self._nilai(interaction, 5)


# ---------- Panel ticket + kategori ----------
class PanelTicket(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def _buat(self, interaction: discord.Interaction, kategori: str):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        # Satu user, satu ticket terbuka
        for ch_id, data in tickets.items():
            if data["owner_id"] == interaction.user.id:
                ch = guild.get_channel(ch_id)
                if ch:
                    await interaction.followup.send(
                        f"Kamu sudah punya ticket terbuka: {ch.mention} ♡",
                        ephemeral=True,
                    )
                    return
        kategori_obj = guild.get_channel(TICKET_CATEGORY_ID) if TICKET_CATEGORY_ID else None
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True, attach_files=True
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True, manage_channels=True
            ),
        }
        if STAFF_ROLE_ID:
            role = guild.get_role(STAFF_ROLE_ID)
            if role:
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True
                )
        nama = f"ticket-{kategori.lower()}-{interaction.user.name}".replace(" ", "-")[:90]
        channel = await guild.create_text_channel(
            nama, category=kategori_obj, overwrites=overwrites,
            topic=f"Ticket {kategori} | Owner: {interaction.user.id}",
        )
        tickets[channel.id] = {
            "owner_id": interaction.user.id,
            "category": kategori,
            "staff_replied": False,
            "staff_id": None,
            "ai_on": True,
            "history": [],
        }
        sapaan = random.choice(TICKET_GREETINGS) if TICKET_GREETINGS else "Halo~! Ticket kamu sudah dibuat!"
        embed = discord.Embed(
            title=f"🎫 Ticket {kategori} — Ashuna di sini!",
            description=(
                f"Halo {interaction.user.mention}! {sapaan}\n\n"
                "Ceritakan masalahmu di channel ini ya~ Aku akan bantu jawab dulu "
                "untuk pertanyaan umum, lalu staff akan mengambil alih kalau diperlukan.\n\n"
                "Klik **Panggil Staff** kalau butuh bantuan manusia segera, "
                "atau **Tutup Ticket** kalau sudah selesai. ♡"
            ),
            color=discord.Color.pink(),
        )
        embed.set_footer(text="Ashuna AI Ticket Bot • teman support yang ceria ♡")
        await channel.send(embed=embed, view=KontrolTicket())
        await interaction.followup.send(f"Ticket dibuat: {channel.mention} ♡", ephemeral=True)

    @discord.ui.button(label="🆘 Bantuan", style=discord.ButtonStyle.primary, custom_id="ashuna_ticket_bantuan")
    async def bantuan(self, interaction, button):
        await self._buat(interaction, "Bantuan")

    @discord.ui.button(label="🚨 Laporan", style=discord.ButtonStyle.danger, custom_id="ashuna_ticket_laporan")
    async def laporan(self, interaction, button):
        await self._buat(interaction, "Laporan")

    @discord.ui.button(label="🛒 Pembelian", style=discord.ButtonStyle.success, custom_id="ashuna_ticket_pembelian")
    async def pembelian(self, interaction, button):
        await self._buat(interaction, "Pembelian")

    @discord.ui.button(label="💬 Lainnya", style=discord.ButtonStyle.secondary, custom_id="ashuna_ticket_lainnya")
    async def lainnya(self, interaction, button):
        await self._buat(interaction, "Lainnya")

    @discord.ui.button(label="💳 Pembayaran", style=discord.ButtonStyle.success, custom_id="ashuna_ticket_bayar", row=1)
    async def bayar(self, interaction, button):
        embed, file = embed_qris()
        if file:
            await interaction.response.send_message(embed=embed, file=file, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)


# ---------- Kontrol ticket ----------
class KontrolTicket(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="📞 Panggil Staff", style=discord.ButtonStyle.primary, custom_id="ashuna_ticket_panggil_staff")
    async def panggil(self, interaction, button):
        data = tickets.get(interaction.channel_id)
        if data:
            data["ai_on"] = False
        role_mention = f"<@&{STAFF_ROLE_ID}>" if STAFF_ROLE_ID else "Staff"
        await interaction.response.send_message(
            f"{role_mention}, {interaction.user.mention} meminta bantuan staff~ "
            "Aku istirahat dulu ya, staff akan segera membantu! ♡"
        )

    @discord.ui.button(label="🔒 Tutup Ticket", style=discord.ButtonStyle.danger, custom_id="ashuna_ticket_tutup")
    async def tutup(self, interaction, button):
        await interaction.response.send_message("Menutup ticket dan menyimpan transkrip... ♡", ephemeral=True)
        await tutup_ticket(interaction.channel)


# ---------- Pesan masuk: AI di ticket + mention ----------
@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        await bot.process_commands(message)
        return
    # DM: Ashuna menyapa dan mengarahkan ke panel ticket di server
    if isinstance(message.channel, discord.DMChannel):
        async with message.channel.typing():
            balasan = await jawab_ashuna(message.content, [])
        await message.channel.send(
            f"{balasan}\n\nKalau butuh bantuan resmi, buat ticket lewat panel ticket di server ya~ ♡"
        )
        await bot.process_commands(message)
        return
    if not message.guild:
        await bot.process_commands(message)
        return
    data = tickets.get(message.channel.id)
    if data and is_staff(message.author):
        data["staff_id"] = message.author.id
    if data and data["ai_on"] and not data["staff_replied"]:
        if is_staff(message.author):
            data["staff_replied"] = True
            data["staff_id"] = message.author.id
        elif message.author.id == data["owner_id"]:
            data["history"].append(message.content)
            async with message.channel.typing():
                jawaban = await jawab_ashuna(message.content, data["history"], data["category"])
            await message.channel.send(f"🌙 **Ashuna:** {jawaban}")
    elif bot.user in message.mentions:
        teks = message.content.replace(f"<@{bot.user.id}>", "").replace(f"<@!{bot.user.id}>", "").strip()
        if teks:
            async with message.channel.typing():
                jawaban = await jawab_ashuna(teks, [])
            await message.reply(
                f"🌙 {jawaban}\n\nKalau butuh bantuan, buat ticket lewat panel ticket ya~ ♡"
            )
        else:
            await message.reply(
                "Halo halo~! Ashuna di sini! (≧◡≦) "
                "Kalau butuh bantuan, klik tombol di panel ticket ya — "
                "ada Bantuan, Laporan, Pembelian, dan Lainnya. "
                "Atau tanya aku langsung pakai `/tanya`! ♡"
            )
    await bot.process_commands(message)


# ---------- Slash commands ----------
@bot.tree.command(name="setup-ticket", description="Kirim panel ticket Ashuna ke satu channel pilihan (admin saja)")
@app_commands.describe(channel="Channel tempat panel ticket dipasang (kosongkan = channel ini)")
@app_commands.checks.has_permissions(administrator=True)
async def setup_ticket(interaction: discord.Interaction, channel: discord.TextChannel | None = None):
    target = channel or interaction.channel
    # Kalau panel lama masih ada di channel lain, hapus supaya panel cuma ada di satu channel.
    config = muat_config_panel()
    lama = config.get(str(interaction.guild_id)) if interaction.guild_id else None
    if lama and lama.get("message_id"):
        try:
            ch_lama = interaction.guild.get_channel(lama["channel_id"])
            if ch_lama and ch_lama.id != target.id:
                pesan_lama = await ch_lama.fetch_message(lama["message_id"])
                await pesan_lama.delete()
        except Exception:
            pass
    embed = discord.Embed(
        title="🌙 Ashuna AI Ticket — Butuh Bantuan?",
        description=(
            "Halo~! Ashuna di sini! (≧◡≦) Klik salah satu tombol di bawah "
            "untuk membuat ticket pribadi. Aku akan menyambutmu di dalam ticket!\n\n"
            "🆘 **Bantuan** — Pertanyaan / bantuan umum\n"
            "🚨 **Laporan** — Laporkan pemain / bug / pelanggaran\n"
            "🛒 **Pembelian** — Masalah order / pembayaran\n"
            "💬 **Lainnya** — Selain di atas\n\n"
            "Hanya kamu dan staff yang bisa melihat ticket kamu. ♡"
        ),
        color=discord.Color.pink(),
    )
    embed.set_footer(text="Ashuna AI Ticket Bot • dibuat dengan ♡")
    pesan = await target.send(embed=embed, view=PanelTicket())
    if interaction.guild_id:
        config[str(interaction.guild_id)] = {
            "channel_id": target.id,
            "message_id": pesan.id,
        }
        simpan_config_panel(config)
    await interaction.response.send_message(
        f"Panel ticket Ashuna dipasang di {target.mention}~ ♡", ephemeral=True
    )


@bot.tree.command(name="set-log-channel", description="Atur channel riwayat transkrip ticket (admin saja)")
@app_commands.describe(channel="Channel tempat riwayat ticket dikirim (kosongkan = lihat pengaturan sekarang)")
@app_commands.checks.has_permissions(administrator=True)
async def set_log_channel(interaction: discord.Interaction, channel: discord.TextChannel | None = None):
    config = muat_config_log()
    if channel is None:
        log = channel_log_aktif(interaction.guild)
        if log:
            await interaction.response.send_message(
                f"Channel riwayat ticket saat ini: {log.mention} ♡", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "Belum ada channel riwayat yang diatur. Jalankan `/set-log-channel` "
                "dengan memilih channel, misal `#riwayat-ticket`~",
                ephemeral=True,
            )
        return
    if interaction.guild_id:
        config[str(interaction.guild_id)] = {"channel_id": channel.id}
        simpan_config_log(config)
    await interaction.response.send_message(
        f"Channel riwayat ticket diatur ke {channel.mention}~ ♡\n"
        "Setiap ticket yang ditutup, transkripnya akan dikirim ke sana.",
        ephemeral=True,
    )


@bot.tree.command(name="tutup", description="Tutup ticket ini dan simpan transkrip")
async def tutup_cmd(interaction: discord.Interaction):
    if interaction.channel_id not in tickets:
        await interaction.response.send_message("Ini bukan channel ticket~", ephemeral=True)
        return
    await interaction.response.send_message("Menutup ticket... ♡", ephemeral=True)
    await tutup_ticket(interaction.channel)


@bot.tree.command(name="tambah", description="Tambahkan user ke ticket ini (staff saja)")
async def tambah(interaction: discord.Interaction, user: discord.Member):
    if not is_staff(interaction.user):
        await interaction.response.send_message("Hanya staff yang bisa~", ephemeral=True)
        return
    await interaction.channel.set_permissions(
        user, view_channel=True, send_messages=True, read_message_history=True
    )
    await interaction.response.send_message(f"{user.mention} ditambahkan ke ticket~ ♡")


@bot.tree.command(name="tanya", description="Tanya apa saja ke Ashuna")
async def tanya_cmd(interaction: discord.Interaction, pertanyaan: str):
    await interaction.response.defer()
    jawaban = await jawab_ashuna(pertanyaan, [])
    await interaction.followup.send(f"🌙 {jawaban}")


@bot.tree.command(name="ashuna", description="Kenalan dengan Ashuna")
async def ashuna_cmd(interaction: discord.Interaction):
    embed = discord.Embed(
        title=f"✨ {PERSONA['name']} — {PERSONA['title']}",
        description=PERSONA["description"],
        color=discord.Color.pink(),
    )
    embed.add_field(
        name="💖 Kepribadian",
        value=" • ".join(PERSONA["personality_traits"]),
        inline=False,
    )
    embed.add_field(name="👗 Outfit", value=PERSONA["outfit"], inline=False)
    embed.add_field(
        name="🎵 Yang Aku Suka",
        value=", ".join(PERSONA["likes"]),
        inline=False,
    )
    embed.add_field(
        name="🎫 Cara Buat Ticket",
        value=(
            "• Klik tombol di panel ticket: Bantuan, Laporan, Pembelian, atau Lainnya\n"
            "• Aku akan menyambutmu di dalam ticket dan bantu jawab dulu\n"
            "• Staff mengambil alih kalau diperlukan\n"
            "• Tutup ticket dengan tombol **Tutup Ticket** atau `/tutup`"
        ),
        inline=False,
    )
    embed.set_footer(text="Ashuna AI Ticket Bot • teman support yang ceria ♡")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="ai", description="Nyalakan / matikan AI di ticket ini (staff saja)")
async def ai_cmd(interaction: discord.Interaction, aktif: bool):
    data = tickets.get(interaction.channel_id)
    if not data or not is_staff(interaction.user):
        await interaction.response.send_message("Hanya staff di dalam ticket yang bisa~", ephemeral=True)
        return
    data["ai_on"] = aktif
    await interaction.response.send_message(
        f"AI Ashuna {'dinyalakan lagi~ ♡' if aktif else 'dimatikan untuk ticket ini, staff mengambil alih ya~'}"
    )


# ---------- QR pembayaran ----------
async def _tampilkan_qris(interaction: discord.Interaction):
    embed, file = embed_qris()
    if file:
        await interaction.response.send_message(embed=embed, file=file)
    else:
        await interaction.response.send_message(embed=embed)


@bot.tree.command(name="qris", description="Tampilkan kode QR pembayaran (QRIS)")
async def qris_cmd(interaction: discord.Interaction):
    await _tampilkan_qris(interaction)


@bot.tree.command(name="bayar", description="Tampilkan kode QR pembayaran (QRIS)")
async def bayar_cmd(interaction: discord.Interaction):
    await _tampilkan_qris(interaction)


@bot.tree.command(name="set-qris", description="Pasang / ganti QR pembayaran (admin saja)")
@app_commands.describe(gambar="Lampiran gambar QRIS (PNG/JPG)", url="Atau URL gambar QRIS")
async def set_qris_cmd(
    interaction: discord.Interaction,
    gambar: discord.Attachment | None = None,
    url: str | None = None,
):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("Hanya admin yang bisa mengganti QR~", ephemeral=True)
        return
    if gambar is None and not (url or "").strip():
        await interaction.response.send_message(
            "Kirim gambar QRIS sebagai lampiran, atau isi URL gambarnya ya~ "
            "Contoh: `/set-qris` + lampirkan gambar, atau `/set-qris url: https://.../qris.png`",
            ephemeral=True,
        )
        return
    await interaction.response.defer(ephemeral=True)
    if gambar is not None:
        nama = (gambar.filename or "").lower()
        if not (gambar.content_type or "").startswith("image/") and not nama.endswith((".png", ".jpg", ".jpeg")):
            await interaction.followup.send("Lampiran itu bukan gambar~ Kirim file PNG atau JPG ya.", ephemeral=True)
            return
        data_bytes = await gambar.read()
        if len(data_bytes) > 5 * 1024 * 1024:
            await interaction.followup.send("Gambarnya terlalu besar (maksimal 5 MB)~", ephemeral=True)
            return
        with open(QRIS_FILE, "wb") as f:
            f.write(data_bytes)
        simpan_config_qris({
            "type": "file", "value": QRIS_FILE,
            "set_by": interaction.user.id, "set_at": _sekarang_iso(),
        })
        await interaction.followup.send(
            "QR pembayaran berhasil dipasang dari gambar yang kamu kirim~ ♡\n"
            "Sekarang `/qris` menampilkan QR yang baru ini. "
            "Untuk menggantinya lagi, jalankan `/set-qris` kapan saja.",
            ephemeral=True,
        )
        return
    tautan = url.strip()
    if not tautan.startswith("http"):
        await interaction.followup.send("URL-nya harus diawali http:// atau https:// ya~", ephemeral=True)
        return
    simpan_config_qris({
        "type": "url", "value": tautan,
        "set_by": interaction.user.id, "set_at": _sekarang_iso(),
    })
    await interaction.followup.send(
        "QR pembayaran berhasil dipasang dari URL itu~ ♡\n"
        "Sekarang `/qris` menampilkan QR dari URL tersebut. "
        "Untuk menggantinya lagi, jalankan `/set-qris` kapan saja.",
        ephemeral=True,
    )


@bot.tree.command(name="hapus-qris", description="Hapus QR pembayaran (admin saja)")
async def hapus_qris_cmd(interaction: discord.Interaction):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("Hanya admin yang bisa menghapus QR~", ephemeral=True)
        return
    simpan_config_qris({"type": "none", "value": ""})
    try:
        if os.path.exists(QRIS_FILE):
            os.remove(QRIS_FILE)
    except Exception:
        pass
    await interaction.response.send_message(
        "QR pembayaran sudah dihapus~ `/qris` sekarang menampilkan penjelasan cara memasang QR lagi. "
        "Pasang lagi kapan saja dengan `/set-qris`. ♡",
        ephemeral=True,
    )


# ---------- Rating bintang ----------
@bot.tree.command(name="bintang", description="Beri bintang untuk ticket terakhirmu yang sudah ditutup")
async def bintang_cmd(interaction: discord.Interaction):
    tertutup = [c for c in _muat_list_json(CLOSED_FILE) if c.get("owner_id") == interaction.user.id]
    tertutup.sort(key=lambda c: c.get("closed_at", ""))
    for c in reversed(tertutup):
        if not sudah_dinilai(c["channel_id"], interaction.user.id):
            data = {
                "owner_id": interaction.user.id,
                "channel_name": c.get("channel_name", "?"),
                "category": c.get("category", "?"),
                "staff_id": c.get("staff_id"),
            }
            embed = discord.Embed(
                title="⭐ Bagaimana pelayanan Ashuna & staff?",
                description=(
                    f"Ticket **#{c.get('channel_name', '?')}** ({c.get('category', '?')}) sudah selesai~ "
                    "Boleh minta bintang untuk pelayanan kami? "
                    "Klik salah satu bintang di bawah ya! ♡"
                ),
                color=discord.Color.gold(),
            )
            await interaction.response.send_message(
                embed=embed, view=BintangView(c["channel_id"], data), ephemeral=True
            )
            return
    await interaction.response.send_message(
        "Tidak ada ticket tertutup yang belum kamu nilai~ "
        "Kalau ticket-mu baru ditutup, cek DM dari Ashuna ya, ada tombol bintangnya di sana! ♡",
        ephemeral=True,
    )


@bot.tree.command(name="riwayat-bintang", description="Lihat riwayat rating bintang (staff saja)")
async def riwayat_bintang_cmd(interaction: discord.Interaction):
    if not is_staff(interaction.user):
        await interaction.response.send_message("Hanya staff yang bisa melihat riwayat rating~", ephemeral=True)
        return
    daftar = _muat_list_json(RATINGS_FILE)
    rata = (sum(r["stars"] for r in daftar) / len(daftar)) if daftar else None
    await interaction.response.send_message(
        embed=embed_riwayat_rating("⭐ Riwayat Bintang — Semua Rating", daftar, rata),
        ephemeral=True,
    )


@bot.tree.command(name="rating-saya", description="Lihat riwayat rating bintangmu sendiri")
async def rating_saya_cmd(interaction: discord.Interaction):
    daftar = [r for r in _muat_list_json(RATINGS_FILE) if r.get("user_id") == interaction.user.id]
    rata = (sum(r["stars"] for r in daftar) / len(daftar)) if daftar else None
    await interaction.response.send_message(
        embed=embed_riwayat_rating("⭐ Rating Saya", daftar, rata),
        ephemeral=True,
    )


@bot.tree.command(name="top-staff", description="Leaderboard rata-rata bintang per staff (staff saja)")
async def top_staff_cmd(interaction: discord.Interaction):
    if not is_staff(interaction.user):
        await interaction.response.send_message("Hanya staff yang bisa melihat leaderboard~", ephemeral=True)
        return
    per_staff: dict[int, list[int]] = {}
    for r in _muat_list_json(RATINGS_FILE):
        sid = r.get("staff_id")
        if sid:
            per_staff.setdefault(sid, []).append(r["stars"])
    if not per_staff:
        await interaction.response.send_message(
            "Belum ada data staff di rating~ Leaderboard muncul setelah ada ticket "
            "yang ditangani staff dan diberi bintang oleh user. ♡",
            ephemeral=True,
        )
        return
    baris = []
    for sid, bintang in sorted(per_staff.items(), key=lambda kv: (-(sum(kv[1]) / len(kv[1])), -len(kv[1]))):
        rata = sum(bintang) / len(bintang)
        member = interaction.guild.get_member(sid) if interaction.guild else None
        nama = member.display_name if member else f"<@{sid}>"
        baris.append(f"{format_bintang(round(rata))} **{nama}** — {rata:.1f}/5.0 dari {len(bintang)} rating")
    embed = discord.Embed(
        title="🏆 Top Staff — Rata-rata Bintang",
        description="\n".join(baris),
        color=discord.Color.gold(),
    )
    embed.set_footer(text="Ashuna AI Ticket Bot • dihitung dari rating user")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.event
async def on_ready():
    bot.add_view(PanelTicket())
    bot.add_view(KontrolTicket())
    try:
        if GUILD_ID:
            await bot.tree.sync(guild=discord.Object(id=GUILD_ID))
        else:
            await bot.tree.sync()
    except Exception as e:
        print(f"[sync gagal] {e}")
    mode = "OpenAI" if OPENAI_API_KEY else "fallback (faq.json + persona.json)"
    print(f"Ashuna AI Ticket Bot online sebagai {bot.user} | Mode AI: {mode}")


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN belum diisi di .env - lihat README.md")
    bot.run(TOKEN)
