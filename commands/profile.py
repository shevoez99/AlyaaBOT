import json
import os
from typing import Optional

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

CONFIG_PATH = "bot_profile.json"
MAX_IMAGE_BYTES = 10 * 1024 * 1024

STATUSES = {
    "online": discord.Status.online,
    "idle": discord.Status.idle,
    "dnd": discord.Status.dnd,
    "invisible": discord.Status.invisible,
}


def load_status() -> str:
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f).get("status", "online")
        except (json.JSONDecodeError, OSError):
            pass
    return "online"


def save_status(status: str):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump({"status": status}, f, indent=2)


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


class BotProfile(commands.Cog):
    botprofile = app_commands.Group(
        name="botprofile",
        description="Edit the bot's own profile (owner only)",
        default_permissions=discord.Permissions(administrator=True),
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.status = load_status()
        self._applied = False

    # ---- shared helpers (used by the Profile cog too) ----------------------
    def get_status(self) -> discord.Status:
        return STATUSES.get(self.status, discord.Status.online)

    async def apply_presence(self, reason: str = "status-change"):
        """Re-apply status AND the rotating activity together, so neither wipes the other."""
        profile = self.bot.get_cog("Profile")
        if profile:
            await profile.update_presence(reason)
        else:
            await self.bot.change_presence(
                status=self.get_status(),
                activity=self.bot.activity,
            )

    # ---- restore status on startup (only if Profile cog isn't loaded) ------
    @commands.Cog.listener()
    async def on_ready(self):
        if self._applied:
            return
        self._applied = True
        if not self.bot.get_cog("Profile"):
            await self.apply_presence("startup")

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
        except aiohttp.ClientError:
            return await interaction.followup.send("❌ Couldn't download that link.")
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
        except aiohttp.ClientError:
            return await interaction.followup.send("❌ Couldn't download that link.")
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
    async def status_cmd(self, interaction: discord.Interaction, mode: app_commands.Choice[str]):
        await interaction.response.defer(ephemeral=True)
        self.status = mode.value
        save_status(self.status)
        await self.apply_presence("status-change")
        await interaction.followup.send(f"✅ Status set to **{mode.name}**")


async def setup(bot: commands.Bot):
    await bot.add_cog(BotProfile(bot))
