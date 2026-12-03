import json
import asyncio
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CONFIG_PATH = DATA_DIR / "welcomeConfig.json"


def load_config() -> dict:
    try:
        if not CONFIG_PATH.exists():
            return {}
        raw = CONFIG_PATH.read_text(encoding="utf-8")
        return json.loads(raw or "{}")
    except Exception as err:
        print(f"[Welcome] Error reading welcomeConfig.json: {err}")
        return {}


def save_config(config: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")


class Welcome(commands.Cog):
    welcome = app_commands.Group(
        name="welcome",
        description="Configure welcome messages for new members",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.lock = asyncio.Lock()

    # ---------- /welcome set ----------
    @welcome.command(name="set", description="Set the channel where welcome messages are sent")
    @app_commands.describe(channel="Select the text channel for welcome messages")
    async def welcome_set(self, interaction: discord.Interaction, channel: discord.TextChannel):
        async with self.lock:
            config = load_config()
            guild_cfg = config.get(str(interaction.guild_id), {})
            guild_cfg["channelId"] = str(channel.id)
            guild_cfg["updatedAt"] = datetime.now(timezone.utc).isoformat()
            config[str(interaction.guild_id)] = guild_cfg
            save_config(config)

        await interaction.response.send_message(
            f"✅ Welcome channel set to {channel.mention}!", ephemeral=True
        )

    # ---------- /welcome dm ----------
    @welcome.command(name="dm", description="Turn welcome DMs on or off")
    @app_commands.describe(enabled="True = also send a DM to new members, False = channel only")
    async def welcome_dm(self, interaction: discord.Interaction, enabled: bool):
        async with self.lock:
            config = load_config()
            guild_cfg = config.get(str(interaction.guild_id), {})
            guild_cfg["dmEnabled"] = enabled
            guild_cfg["updatedAt"] = datetime.now(timezone.utc).isoformat()
            config[str(interaction.guild_id)] = guild_cfg
            save_config(config)

        status = "ON ✅" if enabled else "OFF ❌"
        await interaction.response.send_message(
            f"Welcome DMs are now **{status}**.", ephemeral=True
        )

    # ---------- helper: embed eka hadanna ----------
    def build_embed(self, member: discord.Member) -> discord.Embed:
        embed = discord.Embed(
            color=0x5865F2,
            title=f"Welcome to {member.guild.name}! 🎉",
            description=(
                f"Hey {member.mention}, welcome aboard! We're glad you're here.\n"
                f"You are member **#{member.guild.member_count}**."
            ),
            timestamp=discord.utils.utcnow(),
        )
        embed.set_thumbnail(url=member.display_avatar.replace(size=256).url)
        return embed

    # ---------- Member join listener ----------
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return

        guild_config = load_config().get(str(member.guild.id))
        if not guild_config:
            return

        embed = self.build_embed(member)

        # 1) Channel ekata yawanawa
        channel_id = guild_config.get("channelId")
        if channel_id:
            channel_id = int(channel_id)
            channel = member.guild.get_channel(channel_id)
            if channel is None:
                try:
                    channel = await member.guild.fetch_channel(channel_id)
                except (discord.HTTPException, discord.InvalidData):
                    channel = None

            if channel is not None and isinstance(channel, discord.abc.Messageable):
                try:
                    await channel.send(content=f"Welcome {member.mention}!", embed=embed)
                except discord.HTTPException as err:
                    print(f"[Welcome] Failed to send in channel (guild {member.guild.id}): {err}")

        # 2) DM ekata yawanawa (default eka on)
        if guild_config.get("dmEnabled", True):
            try:
                await member.send(embed=embed)
            except discord.Forbidden:
                print(f"[Welcome] Can't DM {member} ({member.id}) - DMs closed.")
            except discord.HTTPException as err:
                print(f"[Welcome] Failed to DM {member.id}: {err}")


async def setup(bot: commands.Bot):
    await bot.add_cog(Welcome(bot))
