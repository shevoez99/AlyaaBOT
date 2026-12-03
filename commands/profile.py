"""
profile.py - Edit the BOT'S OWN profile from Discord (discord.py 2.x cog)

Owner-only slash commands (group: /botprofile)
  show                       current name / avatar / banner / status / rotation
  name <new>                 change bot username        (Discord limit: 2 changes/hour)
  avatar [image] [url]       change bot avatar          (upload a file OR give a link)
  banner [image] [url]       change bot banner          (needs a recent discord.py, see note)
  status <online|idle|dnd|invisible>
  activity <type> <text> [stream_url]
                             playing / watching / listening / competing / streaming / custom
  rotate_add / rotate_remove / rotate_list / rotate_toggle
                             rotating status messages with live placeholders:
                             {servers} {users} {ping}
  reset                      clear activity + rotation

Everything is saved to bot_profile.json and restored when the bot restarts.

Install:  pip install -U discord.py aiohttp
Load:     await bot.load_extension("profile")   (inside setup_hook, then: await bot.tree.sync())

NOTE: "About Me" / description can't be changed through the bot API.
      Set it in the Developer Portal -> your app -> General Information.
      Banner editing via API needs a recent discord.py; if you get an error, update it
      or set the banner in the Developer Portal (Bot tab).
"""

import itertools
import json
import os
from typing import Optional

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

CONFIG_PATH = "bot_profile.json"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MIN_ROTATE_SECONDS = 60  # presence updates are rate limited, don't go lower

STATUSES = {
    "online": discord.Status.online,
    "idle": discord.Status.idle,
    "dnd": discord.Status.dnd,
    "invisible": discord.Status.invisible,
}
ACTIVITY_TYPES = ["playing", "watching", "listening", "competing", "streaming", "custom"]

DEFAULT_CONFIG = {
    "status": "online",
    "activity": None,  # {"type": str, "name": str, "url": str|None}
    "rotation": {"enabled": False, "interval": 120, "items": []},
}


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = json.loads(json.dumps(DEFAULT_CONFIG))
            merged.update(data)
            return merged
        except (json.JSONDecodeError, OSError):
            pass
    return json.loads(json.dumps(DEFAULT_CONFIG))


def save_config(cfg: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def make_activity(kind: str, name: str, url: Optional[str] = None) -> discord.BaseActivity:
    if kind == "playing":
        return discord.Game(name=name)
    if kind == "streaming":
        return discord.Streaming(name=name, url=url or "https://twitch.tv/discord")
    if kind == "custom":
        return discord.CustomActivity(name=name)
    types = {
        "watching": discord.ActivityType.watching,
        "listening": discord.ActivityType.listening,
        "competing": discord.ActivityType.competing,
    }
    return discord.Activity(type=types[kind], name=name)


def describe(act: Optional[dict]) -> str:
    if not act:
        return "none"
    return f"{act['type'].capitalize()} **{act['name']}**"


async def owner_only(interaction: discord.Interaction) -> bool:
    return await interaction.client.is_owner(interaction.user)


async def fetch_image(attachment: Optional[discord.Attachment], url: Optional[str]) -> bytes:
    """Return image bytes from an upload or a URL. Raises ValueError with a friendly message."""
    if attachment:
        if not (attachment.content_type or "").startswith("image/"):
            raise ValueError("That file isn't an image.")
        if attachment.size > MAX_IMAGE_BYTES:
            raise ValueError("Image is too big (max 10 MB).")
        return await attachment.read()
    if url:
        if not url.lower().startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    raise ValueError(f"Couldn't download the image (HTTP {resp.status}).")
                if not resp.headers.get("Content-Type", "").startswith("image/"):
                    raise ValueError("That link isn't a direct image link.")
                data = await resp.content.read(MAX_IMAGE_BYTES + 1)
                if len(data) > MAX_IMAGE_BYTES:
                    raise ValueError("Image is too big (max 10 MB).")
                return data
    raise ValueError("Give me an `image` upload or a `url`.")


# ----------------------------------------------------------------------------
# cog
# ----------------------------------------------------------------------------
class BotProfile(commands.Cog):
    botprofile = app_commands.Group(
        name="botprofile",
        description="Edit the bot's own profile (owner only)",
        default_permissions=discord.Permissions(administrator=True),
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = load_config()
        self._cycle = None
        self._applied = False

    async def cog_unload(self):
        self.rotator.cancel()

    # ---- startup / restore -------------------------------------------------
    @commands.Cog.listener()
    async def on_ready(self):
        if self._applied:
            return
        self._applied = True
        await self.apply_presence()
        self.restart_rotation()

    async def apply_presence(self, activity: Optional[dict] = None):
        act = activity or self.cfg["activity"]
        activity_obj = make_activity(act["type"], self.fmt(act["name"]), act.get("url")) if act else None
        await self.bot.change_presence(
            status=STATUSES.get(self.cfg["status"], discord.Status.online),
            activity=activity_obj,
        )

    def fmt(self, text: str) -> str:
        """fill placeholders"""
        return (
            text.replace("{servers}", str(len(self.bot.guilds)))
            .replace("{users}", str(sum(g.member_count or 0 for g in self.bot.guilds)))
            .replace("{ping}", f"{round(self.bot.latency * 1000)}ms")
        )

    # ---- rotation ----------------------------------------------------------
    def restart_rotation(self):
        self.rotator.cancel()
        rot = self.cfg["rotation"]
        if rot["enabled"] and rot["items"]:
            self._cycle = itertools.cycle(rot["items"])
            self.rotator.change_interval(seconds=max(MIN_ROTATE_SECONDS, rot["interval"]))
            self.rotator.start()

    @tasks.loop(seconds=120)
    async def rotator(self):
        if self._cycle:
            await self.apply_presence(next(self._cycle))

    @rotator.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    # ---- error handling ----------------------------------------------------
    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CheckFailure):
            msg = "🔒 Only the bot owner can use this."
        else:
            msg = f"❌ Something went wrong: `{error}`"
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    # ---- /botprofile show ---------------------------------------------------
    @botprofile.command(name="show", description="Show the bot's current profile settings")
    @app_commands.check(owner_only)
    async def show(self, interaction: discord.Interaction):
        user = self.bot.user
        rot = self.cfg["rotation"]
        embed = discord.Embed(title=f"🤖 {user.name}", colour=discord.Colour.blurple())
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.add_field(name="Status", value=self.cfg["status"], inline=True)
        embed.add_field(name="Activity", value=describe(self.cfg["activity"]), inline=True)
        embed.add_field(
            name="Rotation",
            value=(
                f"{'✅ on' if rot['enabled'] else '❌ off'} • every {rot['interval']}s • "
                f"{len(rot['items'])} item(s)"
            ),
            inline=False,
        )
        embed.add_field(name="Servers", value=str(len(self.bot.guilds)), inline=True)
        embed.add_field(name="Ping", value=f"{round(self.bot.latency * 1000)}ms", inline=True)
        banner = getattr(user, "banner", None)
        if banner:
            embed.set_image(url=banner.url)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ---- /botprofile name ---------------------------------------------------
    @botprofile.command(name="name", description="Change the bot's username")
    @app_commands.describe(new_name="2-32 characters")
    @app_commands.check(owner_only)
    async def name(self, interaction: discord.Interaction, new_name: app_commands.Range[str, 2, 32]):
        await interaction.response.defer(ephemeral=True)
        try:
            await self.bot.user.edit(username=new_name)
        except discord.HTTPException as e:
            return await interaction.followup.send(
                f"❌ Discord refused it: `{e.text}`\n(Username can only be changed ~2 times per hour.)"
            )
        await interaction.followup.send(f"✅ Bot name is now **{new_name}**")

    # ---- /botprofile avatar -------------------------------------------------
    @botprofile.command(name="avatar", description="Change the bot's avatar")
    @app_commands.describe(image="Upload an image (png/jpg/gif)", url="…or a direct image link")
    @app_commands.check(owner_only)
    async def avatar(
        self, interaction: discord.Interaction,
        image: Optional[discord.Attachment] = None, url: Optional[str] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            data = await fetch_image(image, url)
            await self.bot.user.edit(avatar=data)
        except ValueError as e:
            return await interaction.followup.send(f"❌ {e}")
        except discord.HTTPException as e:
            return await interaction.followup.send(f"❌ Discord refused it: `{e.text}`")
        embed = discord.Embed(title="✅ Avatar updated", colour=discord.Colour.green())
        embed.set_thumbnail(url=self.bot.user.display_avatar.url)
        await interaction.followup.send(embed=embed)

    # ---- /botprofile banner -------------------------------------------------
    @botprofile.command(name="banner", description="Change the bot's profile banner")
    @app_commands.describe(image="Upload an image (png/jpg/gif)", url="…or a direct image link")
    @app_commands.check(owner_only)
    async def banner(
        self, interaction: discord.Interaction,
        image: Optional[discord.Attachment] = None, url: Optional[str] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            data = await fetch_image(image, url)
            await self.bot.user.edit(banner=data)
        except ValueError as e:
            return await interaction.followup.send(f"❌ {e}")
        except TypeError:
            return await interaction.followup.send(
                "❌ Your discord.py version doesn't support banner editing.\n"
                "Run `pip install -U discord.py`, or set it in the Developer Portal → Bot tab."
            )
        except discord.HTTPException as e:
            return await interaction.followup.send(f"❌ Discord refused it: `{e.text}`")
        await interaction.followup.send("✅ Banner updated!")

    # ---- /botprofile status -------------------------------------------------
    @botprofile.command(name="status", description="Set the bot's online status")
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="🟢 Online", value="online"),
            app_commands.Choice(name="🌙 Idle", value="idle"),
            app_commands.Choice(name="⛔ Do Not Disturb", value="dnd"),
            app_commands.Choice(name="⚫ Invisible", value="invisible"),
        ]
    )
    @app_commands.check(owner_only)
    async def status(self, interaction: discord.Interaction, mode: app_commands.Choice[str]):
        self.cfg["status"] = mode.value
        save_config(self.cfg)
        await self.apply_presence()
        await interaction.response.send_message(f"✅ Status set to **{mode.name}**", ephemeral=True)

    # ---- /botprofile activity -----------------------------------------------
    @botprofile.command(name="activity", description="Set the bot's activity text")
    @app_commands.describe(
        type="What kind of activity", text="Text. Placeholders: {servers} {users} {ping}",
        stream_url="Only for 'streaming' (twitch/youtube link)",
    )
    @app_commands.choices(type=[app_commands.Choice(name=t.capitalize(), value=t) for t in ACTIVITY_TYPES])
    @app_commands.check(owner_only)
    async def activity(
        self, interaction: discord.Interaction, type: app_commands.Choice[str],
        text: app_commands.Range[str, 1, 128], stream_url: Optional[str] = None,
    ):
        if type.value == "streaming" and stream_url and not stream_url.startswith(("http://", "https://")):
            return await interaction.response.send_message("❌ Stream URL must start with http(s)://", ephemeral=True)
        self.cfg["activity"] = {"type": type.value, "name": text, "url": stream_url}
        # a fixed activity replaces rotation
        self.cfg["rotation"]["enabled"] = False
        save_config(self.cfg)
        self.restart_rotation()
        await self.apply_presence()
        await interaction.response.send_message(
            f"✅ Activity set: {describe(self.cfg['activity'])}", ephemeral=True
        )

    # ---- rotation commands --------------------------------------------------
    @botprofile.command(name="rotate_add", description="Add a status to the rotation list")
    @app_commands.choices(type=[app_commands.Choice(name=t.capitalize(), value=t) for t in ACTIVITY_TYPES])
    @app_commands.check(owner_only)
    async def rotate_add(
        self, interaction: discord.Interaction, type: app_commands.Choice[str],
        text: app_commands.Range[str, 1, 128],
    ):
        items = self.cfg["rotation"]["items"]
        if len(items) >= 15:
            return await interaction.response.send_message("❌ Max 15 rotation items.", ephemeral=True)
        items.append({"type": type.value, "name": text, "url": None})
        save_config(self.cfg)
        if self.cfg["rotation"]["enabled"]:
            self.restart_rotation()
        await interaction.response.send_message(f"✅ Added #{len(items)}: {describe(items[-1])}", ephemeral=True)

    @botprofile.command(name="rotate_remove", description="Remove a rotation item by its number")
    @app_commands.check(owner_only)
    async def rotate_remove(self, interaction: discord.Interaction, number: int):
        items = self.cfg["rotation"]["items"]
        if not 1 <= number <= len(items):
            return await interaction.response.send_message("❌ Invalid number. Use `/botprofile rotate_list`.", ephemeral=True)
        removed = items.pop(number - 1)
        save_config(self.cfg)
        if self.cfg["rotation"]["enabled"]:
            self.restart_rotation()
        await interaction.response.send_message(f"🗑️ Removed: {describe(removed)}", ephemeral=True)

    @botprofile.command(name="rotate_list", description="List rotation items")
    @app_commands.check(owner_only)
    async def rotate_list(self, interaction: discord.Interaction):
        items = self.cfg["rotation"]["items"]
        if not items:
            return await interaction.response.send_message("Nothing here yet. Use `/botprofile rotate_add`.", ephemeral=True)
        lines = [f"`{i}.` {describe(it)}" for i, it in enumerate(items, 1)]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @botprofile.command(name="rotate_toggle", description="Turn status rotation on/off")
    @app_commands.describe(enabled="On or off", interval=f"Seconds between changes (min {MIN_ROTATE_SECONDS})")
    @app_commands.check(owner_only)
    async def rotate_toggle(
        self, interaction: discord.Interaction, enabled: bool,
        interval: Optional[app_commands.Range[int, MIN_ROTATE_SECONDS, 3600]] = None,
    ):
        rot = self.cfg["rotation"]
        if enabled and not rot["items"]:
            return await interaction.response.send_message("❌ Add some items first with `/botprofile rotate_add`.", ephemeral=True)
        rot["enabled"] = enabled
        if interval:
            rot["interval"] = interval
        save_config(self.cfg)
        self.restart_rotation()
        if not enabled:
            await self.apply_presence()
        await interaction.response.send_message(
            f"✅ Rotation {'enabled' if enabled else 'disabled'}"
            + (f" (every {rot['interval']}s)" if enabled else ""),
            ephemeral=True,
        )

    # ---- /botprofile reset ---------------------------------------------------
    @botprofile.command(name="reset", description="Clear activity and rotation")
    @app_commands.check(owner_only)
    async def reset(self, interaction: discord.Interaction):
        self.cfg["activity"] = None
        self.cfg["rotation"] = {"enabled": False, "interval": 120, "items": []}
        save_config(self.cfg)
        self.restart_rotation()
        await self.apply_presence()
        await interaction.response.send_message("♻️ Activity and rotation cleared.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(BotProfile(bot))
