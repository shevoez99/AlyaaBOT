"""
Advanced Profile System (discord.py 2.x)

Features
  • Pretty profile embed (status, activity, level bar, rank, rep, badges, socials)
  • Button + Modal based editor  (/profile edit  or the ✏️ button on your profile)
  • Theme colour picker, privacy toggle, birthday, socials, banner, custom title
  • XP / Levels from chatting (60s cooldown) + level-up messages
  • Reputation system (+1 rep, 12h cooldown)
  • Auto badges + custom badges given by admins
  • Leaderboard (XP / Rep / Messages)
  • Safe JSON storage (atomic writes + autosave)
"""

import asyncio
import copy
import json
import os
import random
import re
import time
from datetime import datetime
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

DATA_FILE = "profiles.json"
XP_COOLDOWN = 60          # seconds between XP gains
XP_RANGE = (15, 25)
REP_COOLDOWN = 12 * 3600  # seconds

THEMES = {
    "Blurple": "#5865F2",
    "Crimson": "#ED4245",
    "Emerald": "#2ECC71",
    "Sunset": "#FF7A18",
    "Gold": "#F1C40F",
    "Ocean": "#1ABC9C",
    "Pink": "#FF69B4",
    "Violet": "#9B59B6",
    "Midnight": "#2C2F33",
}

STATUS = {
    discord.Status.online: "🟢 Online",
    discord.Status.idle: "🌙 Idle",
    discord.Status.dnd: "⛔ Do Not Disturb",
    discord.Status.offline: "⚫ Offline",
}

SOCIAL_URLS = {
    "instagram": ("Instagram", "https://instagram.com/{}"),
    "github": ("GitHub", "https://github.com/{}"),
    "youtube": ("YouTube", "https://youtube.com/@{}"),
    "tiktok": ("TikTok", "https://tiktok.com/@{}"),
}

DEFAULTS = {
    "bio": None, "title": None, "age": None, "birthday": None,
    "location": None, "hobby": None, "favorite_game": None,
    "color": "#5865F2", "banner": None, "socials": {},
    "private": False, "badges": [],
    "xp": 0, "messages": 0, "rep": 0, "last_rep": 0.0,
}
CUSTOM_KEYS = ["bio", "title", "age", "birthday", "location", "hobby",
               "favorite_game", "color", "banner", "socials", "private"]

HANDLE_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,40}$")
COLOR_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")


# ───────────────────────── storage ─────────────────────────
class Store:
    def __init__(self, path: str = DATA_FILE):
        self.path = path
        self.data: dict = {}
        self.dirty = False
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                self.data = json.load(f)

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)
        self.dirty = False

    def get(self, uid: int) -> dict:
        p = self.data.setdefault(str(uid), {})
        for k, v in DEFAULTS.items():
            p.setdefault(k, copy.deepcopy(v))
        return p

    def update(self, uid: int, **fields):
        self.get(uid).update(fields)
        self.save()

    def reset(self, uid: int):
        p = self.get(uid)
        for k in CUSTOM_KEYS:
            p[k] = copy.deepcopy(DEFAULTS[k])
        self.save()


# ───────────────────────── helpers ─────────────────────────
def xp_for_level(n: int) -> int:
    return 5 * n * n + 50 * n + 100


def level_info(total_xp: int):
    lvl, xp = 0, total_xp
    while xp >= xp_for_level(lvl):
        xp -= xp_for_level(lvl)
        lvl += 1
    return lvl, xp, xp_for_level(lvl)


def bar(cur: int, need: int, size: int = 10) -> str:
    filled = int(cur / need * size) if need else 0
    return "▰" * filled + "▱" * (size - filled)


def to_color(hex_str: Optional[str]) -> discord.Color:
    try:
        return discord.Color(int((hex_str or "#5865F2").lstrip("#"), 16))
    except ValueError:
        return discord.Color.blurple()


def fmt_time(seconds: float) -> str:
    h, m = int(seconds // 3600), int(seconds % 3600 // 60)
    return f"{h}h {m}m" if h else f"{m}m"


def text_input(label, value=None, max_length=100, placeholder=None, paragraph=False):
    return discord.ui.TextInput(
        label=label,
        default=str(value) if value is not None else None,
        required=False,
        max_length=max_length,
        placeholder=placeholder,
        style=discord.TextStyle.paragraph if paragraph else discord.TextStyle.short,
    )


# ───────────────────────── modals ─────────────────────────
class InfoModal(discord.ui.Modal, title="✏️ Edit Info"):
    def __init__(self, cog: "Profile", p: dict):
        super().__init__()
        self.cog = cog
        self.bio = text_input("Bio", p["bio"], 200, "Tell us about yourself", True)
        self.age = text_input("Age", p["age"], 3, "e.g. 18")
        self.location = text_input("Location", p["location"], 50, "e.g. Negombo")
        self.hobby = text_input("Hobby", p["hobby"], 50)
        self.game = text_input("Favorite Game", p["favorite_game"], 50)
        for item in (self.bio, self.age, self.location, self.hobby, self.game):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        age = self.age.value.strip()
        if age and (not age.isdigit() or not 5 <= int(age) <= 100):
            return await interaction.response.send_message("❌ Age eka 5-100 athara number ekak wenna one.", ephemeral=True)
        self.cog.store.update(
            interaction.user.id,
            bio=self.bio.value.strip() or None,
            age=int(age) if age else None,
            location=self.location.value.strip() or None,
            hobby=self.hobby.value.strip() or None,
            favorite_game=self.game.value.strip() or None,
        )
        await interaction.response.send_message("✅ Info update unaa!", ephemeral=True,
                                                embed=self.cog.build_embed(interaction.user, interaction.user))


class StyleModal(discord.ui.Modal, title="🎨 Edit Style"):
    def __init__(self, cog: "Profile", p: dict):
        super().__init__()
        self.cog = cog
        self.title_in = text_input("Custom Title", p["title"], 40, "e.g. Night Owl 🦉")
        self.color = text_input("Embed Color (hex)", p["color"], 7, "#5865F2")
        self.banner = text_input("Banner Image URL", p["banner"], 300, "https://...")
        self.birthday = text_input("Birthday (DD-MM)", p["birthday"], 5, "e.g. 25-12")
        for item in (self.title_in, self.color, self.banner, self.birthday):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        color = self.color.value.strip()
        banner = self.banner.value.strip()
        bday = self.birthday.value.strip()

        if color and not COLOR_RE.match(color):
            return await interaction.response.send_message("❌ Color eka hex wenna one (e.g. `#ff0000`).", ephemeral=True)
        if banner and not banner.startswith(("http://", "https://")):
            return await interaction.response.send_message("❌ Banner eka valid URL ekak wenna one.", ephemeral=True)
        if bday:
            try:
                datetime.strptime(f"{bday}-2000", "%d-%m-%Y")
            except ValueError:
                return await interaction.response.send_message("❌ Birthday eka `DD-MM` format eken denna (e.g. `25-12`).", ephemeral=True)

        if color:
            color = "#" + color.lstrip("#").lower()
        self.cog.store.update(
            interaction.user.id,
            title=self.title_in.value.strip() or None,
            color=color or DEFAULTS["color"],
            banner=banner or None,
            birthday=bday or None,
        )
        await interaction.response.send_message("✅ Style update unaa!", ephemeral=True,
                                                embed=self.cog.build_embed(interaction.user, interaction.user))


class SocialsModal(discord.ui.Modal, title="🔗 Edit Socials"):
    def __init__(self, cog: "Profile", p: dict):
        super().__init__()
        self.cog = cog
        s = p.get("socials", {})
        self.inputs = {
            "instagram": text_input("Instagram username", s.get("instagram"), 40),
            "github": text_input("GitHub username", s.get("github"), 40),
            "youtube": text_input("YouTube handle", s.get("youtube"), 40),
            "tiktok": text_input("TikTok username", s.get("tiktok"), 40),
            "website": text_input("Website (https://...)", s.get("website"), 100),
        }
        for item in self.inputs.values():
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        socials = {}
        for key, field in self.inputs.items():
            value = field.value.strip()
            if not value:
                continue
            if key == "website":
                if not value.startswith(("http://", "https://")):
                    return await interaction.response.send_message("❌ Website eka `https://` walin patan ganna one.", ephemeral=True)
            else:
                value = value.lstrip("@")
                if not HANDLE_RE.match(value):
                    return await interaction.response.send_message(f"❌ `{key}` username eka invalid.", ephemeral=True)
            socials[key] = value
        self.cog.store.update(interaction.user.id, socials=socials)
        await interaction.response.send_message("✅ Socials update unaa!", ephemeral=True,
                                                embed=self.cog.build_embed(interaction.user, interaction.user))


# ───────────────────────── views ─────────────────────────
class ConfirmReset(discord.ui.View):
    def __init__(self, cog: "Profile", user_id: int):
        super().__init__(timeout=30)
        self.cog, self.user_id = cog, user_id

    @discord.ui.button(label="Yes, reset", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.cog.store.reset(self.user_id)
        await interaction.response.edit_message(content="🔄 Profile eka reset una (XP, rep, badges ain une na).", view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Cancelled.", view=None)


class EditView(discord.ui.View):
    def __init__(self, cog: "Profile", user_id: int):
        super().__init__(timeout=300)
        self.cog, self.user_id = cog, user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Meka oyage panel eka na.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Info", emoji="📝", style=discord.ButtonStyle.primary, row=0)
    async def info(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(InfoModal(self.cog, self.cog.store.get(self.user_id)))

    @discord.ui.button(label="Style", emoji="🎨", style=discord.ButtonStyle.primary, row=0)
    async def style(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(StyleModal(self.cog, self.cog.store.get(self.user_id)))

    @discord.ui.button(label="Socials", emoji="🔗", style=discord.ButtonStyle.primary, row=0)
    async def socials(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(SocialsModal(self.cog, self.cog.store.get(self.user_id)))

    @discord.ui.button(label="Preview", emoji="👁️", style=discord.ButtonStyle.secondary, row=1)
    async def preview(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(embed=self.cog.build_embed(interaction.user, interaction.user), ephemeral=True)

    @discord.ui.button(label="Privacy", emoji="🔒", style=discord.ButtonStyle.secondary, row=1)
    async def privacy(self, interaction: discord.Interaction, button: discord.ui.Button):
        p = self.cog.store.get(self.user_id)
        self.cog.store.update(self.user_id, private=not p["private"])
        state = "ON 🔒 (age & birthday hide wenawa)" if not p["private"] else "OFF 🔓"
        await interaction.response.send_message(f"Privacy mode: **{state}**", ephemeral=True)

    @discord.ui.button(label="Reset", emoji="🗑️", style=discord.ButtonStyle.danger, row=1)
    async def reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Profile eka reset karanna hari da?",
                                                view=ConfirmReset(self.cog, self.user_id), ephemeral=True)

    @discord.ui.select(
        placeholder="🎨 Theme color ekak select karanna",
        options=[discord.SelectOption(label=n, value=h, description=h) for n, h in THEMES.items()],
        row=2,
    )
    async def theme(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.cog.store.update(self.user_id, color=select.values[0])
        await interaction.response.send_message("✅ Theme update unaa!", ephemeral=True,
                                                embed=self.cog.build_embed(interaction.user, interaction.user))


class ProfileView(discord.ui.View):
    def __init__(self, cog: "Profile", target: discord.Member, viewer_id: int):
        super().__init__(timeout=180)
        self.cog, self.target, self.viewer_id = cog, target, viewer_id
        if target.id == viewer_id:
            self.remove_item(self.rep_btn)
        else:
            self.remove_item(self.edit_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.viewer_id:
            await interaction.response.send_message("Oyage profile ekata `/profile view` use karanna.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Edit Profile", emoji="✏️", style=discord.ButtonStyle.primary)
    async def edit_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("**Profile Editor** - mokakda edit karanna one?",
                                                view=EditView(self.cog, interaction.user.id), ephemeral=True)

    @discord.ui.button(label="Give Rep", emoji="👍", style=discord.ButtonStyle.success)
    async def rep_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.give_rep(interaction, self.target)


# ───────────────────────── cog ─────────────────────────
class Profile(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.store = Store()
        self._xp_cd: dict[int, float] = {}

    async def cog_load(self):
        self.autosave.start()

    async def cog_unload(self):
        self.autosave.cancel()
        self.store.save()

    @tasks.loop(seconds=30)
    async def autosave(self):
        if self.store.dirty:
            await asyncio.to_thread(self.store.save)

    # ----- XP / messages -----
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        p = self.store.get(message.author.id)
        p["messages"] += 1
        self.store.dirty = True

        now = time.time()
        if now - self._xp_cd.get(message.author.id, 0) < XP_COOLDOWN:
            return
        self._xp_cd[message.author.id] = now

        before = level_info(p["xp"])[0]
        p["xp"] += random.randint(*XP_RANGE)
        after = level_info(p["xp"])[0]
        if after > before:
            try:
                await message.channel.send(
                    f"🎉 {message.author.mention} **Level {after}** ekata gihin!",
                    allowed_mentions=discord.AllowedMentions(users=[message.author]),
                    delete_after=15,
                )
            except discord.HTTPException:
                pass

    # ----- logic -----
    def auto_badges(self, member: discord.Member, p: dict) -> list[str]:
        badges = []
        lvl = level_info(p["xp"])[0]
        if member.guild_permissions.administrator:
            badges.append("👑 Admin")
        if member.premium_since:
            badges.append("🚀 Booster")
        if lvl >= 25:
            badges.append("💎 Level 25+")
        elif lvl >= 10:
            badges.append("⭐ Level 10+")
        if p["rep"] >= 10:
            badges.append("❤️ Respected")
        if p["messages"] >= 1000:
            badges.append("💬 Chatterbox")
        if member.joined_at and (discord.utils.utcnow() - member.joined_at).days >= 365:
            badges.append("🕰️ Veteran")
        return badges

    def rank_of(self, uid: int) -> int:
        ordered = sorted(self.store.data.items(), key=lambda kv: kv[1].get("xp", 0), reverse=True)
        for i, (k, _) in enumerate(ordered, 1):
            if k == str(uid):
                return i
        return len(ordered)

    def build_embed(self, member: discord.Member, viewer: discord.abc.User) -> discord.Embed:
        p = self.store.get(member.id)
        hide = p["private"] and viewer.id != member.id

        desc = f"*{p['title']}*\n\n" if p["title"] else ""
        desc += p["bio"] or "No bio set."
        embed = discord.Embed(title=member.display_name, description=desc,
                              color=to_color(p["color"]), timestamp=discord.utils.utcnow())
        embed.set_thumbnail(url=member.display_avatar.url)

        status = STATUS.get(member.status, "⚫ Offline")
        activity = next((a for a in member.activities if a.type != discord.ActivityType.custom), None)
        embed.add_field(name="Status", value=status + (f"\n🎮 {activity.name}" if activity else ""), inline=True)

        lvl, cur, need = level_info(p["xp"])
        embed.add_field(name=f"Level {lvl} • Rank #{self.rank_of(member.id)}",
                        value=f"`{bar(cur, need)}` {cur}/{need} XP", inline=True)
        embed.add_field(name="Stats", value=f"👍 **{p['rep']}** rep\n💬 **{p['messages']}** messages", inline=True)

        info = []
        if p["age"] and not hide:
            info.append(f"🎂 **Age:** {p['age']}")
        if p["birthday"] and not hide:
            info.append(f"🎁 **Birthday:** {p['birthday']}")
        if p["location"]:
            info.append(f"📍 **Location:** {p['location']}")
        if p["hobby"]:
            info.append(f"🎯 **Hobby:** {p['hobby']}")
        if p["favorite_game"]:
            info.append(f"🕹️ **Favorite Game:** {p['favorite_game']}")
        if info:
            embed.add_field(name="About", value="\n".join(info), inline=False)

        links = []
        for key, value in p["socials"].items():
            if key == "website":
                links.append(f"[Website]({value})")
            elif key in SOCIAL_URLS:
                name, url = SOCIAL_URLS[key]
                links.append(f"[{name}]({url.format(value)})")
        if links:
            embed.add_field(name="Socials", value=" • ".join(links), inline=False)

        badges = self.auto_badges(member, p) + p["badges"]
        if badges:
            embed.add_field(name="Badges", value=" ".join(f"`{b}`" for b in badges), inline=False)

        dates = f"Account: {discord.utils.format_dt(member.created_at, 'D')}"
        if member.joined_at:
            dates += f"\nJoined: {discord.utils.format_dt(member.joined_at, 'R')}"
        embed.add_field(name="Dates", value=dates, inline=False)

        if p["banner"]:
            embed.set_image(url=p["banner"])
        embed.set_footer(text=f"ID: {member.id}")
        return embed

    async def give_rep(self, interaction: discord.Interaction, target: discord.Member):
        if target.id == interaction.user.id:
            return await interaction.response.send_message("❌ Oyatama rep denna be.", ephemeral=True)
        if target.bot:
            return await interaction.response.send_message("❌ Bots lata rep denna be.", ephemeral=True)

        giver = self.store.get(interaction.user.id)
        remaining = REP_COOLDOWN - (time.time() - giver["last_rep"])
        if remaining > 0:
            return await interaction.response.send_message(
                f"⏳ Aye rep denna **{fmt_time(remaining)}** kalin inna one.", ephemeral=True)

        giver["last_rep"] = time.time()
        self.store.get(target.id)["rep"] += 1
        self.store.save()
        await interaction.response.send_message(f"👍 {interaction.user.mention} gave **{target.display_name}** +1 rep!")

    # ----- commands -----
    profile = app_commands.Group(name="profile", description="Profile commands", guild_only=True)

    @profile.command(name="view", description="Profile ekak balanna")
    @app_commands.describe(member="Kawuruge profile eka (optional)")
    async def view(self, interaction: discord.Interaction, member: Optional[discord.Member] = None):
        member = member or interaction.user
        await interaction.response.send_message(
            embed=self.build_embed(member, interaction.user),
            view=ProfileView(self, member, interaction.user.id),
        )

    @profile.command(name="edit", description="Profile editor panel eka open karanna")
    async def edit(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            "**Profile Editor** - mokakda edit karanna one?",
            view=EditView(self, interaction.user.id), ephemeral=True,
        )

    @profile.command(name="rep", description="Kenekta +1 rep denna")
    async def rep(self, interaction: discord.Interaction, member: discord.Member):
        await self.give_rep(interaction, member)

    @profile.command(name="leaderboard", description="Top 10 leaderboard")
    @app_commands.choices(sort=[
        app_commands.Choice(name="XP / Level", value="xp"),
        app_commands.Choice(name="Reputation", value="rep"),
        app_commands.Choice(name="Messages", value="messages"),
    ])
    async def leaderboard(self, interaction: discord.Interaction, sort: Optional[app_commands.Choice[str]] = None):
        key = sort.value if sort else "xp"
        ordered = sorted(self.store.data.items(), key=lambda kv: kv[1].get(key, 0), reverse=True)

        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for uid, p in ordered:
            member = interaction.guild.get_member(int(uid))
            if not member or p.get(key, 0) <= 0:
                continue
            prefix = medals[len(lines)] if len(lines) < 3 else f"`#{len(lines) + 1}`"
            value = f"Level {level_info(p['xp'])[0]} ({p['xp']} XP)" if key == "xp" else p[key]
            lines.append(f"{prefix} **{member.display_name}** - {value}")
            if len(lines) == 10:
                break

        embed = discord.Embed(
            title=f"🏆 Leaderboard - {key.upper()}",
            description="\n".join(lines) or "Thama data na.",
            color=discord.Color.gold(),
        )
        await interaction.response.send_message(embed=embed)

    # ----- admin: badges -----
    @profile.command(name="badge-give", description="[Admin] Custom badge ekak denna")
    @app_commands.describe(member="Kawuruta da", badge="Badge eka (e.g. 🏆 Event Winner)")
    async def badge_give(self, interaction: discord.Interaction, member: discord.Member,
                         badge: app_commands.Range[str, 1, 30]):
        if not interaction.user.guild_permissions.manage_guild:
            return await interaction.response.send_message("❌ Manage Server permission one.", ephemeral=True)
        p = self.store.get(member.id)
        if badge in p["badges"] or len(p["badges"]) >= 10:
            return await interaction.response.send_message("❌ Already thiyenawa, nattam badges 10 yanna ek.", ephemeral=True)
        p["badges"].append(badge)
        self.store.save()
        await interaction.response.send_message(f"✅ {member.mention} ta `{badge}` badge eka dunna.")

    @profile.command(name="badge-remove", description="[Admin] Badge ekak ain karanna")
    async def badge_remove(self, interaction: discord.Interaction, member: discord.Member,
                           badge: app_commands.Range[str, 1, 30]):
        if not interaction.user.guild_permissions.manage_guild:
            return await interaction.response.send_message("❌ Manage Server permission one.", ephemeral=True)
        p = self.store.get(member.id)
        if badge not in p["badges"]:
            return await interaction.response.send_message("❌ Ehema badge ekak na.", ephemeral=True)
        p["badges"].remove(badge)
        self.store.save()
        await interaction.response.send_message(f"🗑️ {member.mention} ge `{badge}` badge eka ain kala.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Profile(bot))
