import time
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks
from discord.http import Route

try:
    from zoneinfo import ZoneInfo
    TIME_ZONE = ZoneInfo("Asia/Colombo")
except Exception:
    # tzdata නැති Windows වලට fallback (ශ්‍රී ලංකාව UTC+5:30)
    TIME_ZONE = timezone(timedelta(hours=5, minutes=30))

BIO_INTERVAL_SECONDS = 15 * 60
STREAMING_URL = "https://www.youtube.com/watch?v=lB70IlPDKgI"

ACTIVITY_TYPES = [
    discord.ActivityType.playing,
    discord.ActivityType.streaming,
    discord.ActivityType.listening,
    discord.ActivityType.watching,
    discord.ActivityType.competing,
]

ACTIVITY_TYPE_NAMES = {
    discord.ActivityType.playing: "Playing",
    discord.ActivityType.streaming: "Streaming",
    discord.ActivityType.listening: "Listening",
    discord.ActivityType.watching: "Watching",
    discord.ActivityType.competing: "Competing",
}

BIO_PHRASES = {
    "morning": [
        "🌅 𝗦𝗼𝗳𝘁 𝗺𝗼𝗿𝗻𝗶𝗻𝗴 𝗹𝗶𝗴𝗵𝘁 & 𝗳𝗿𝗲𝘀𝗵 𝗲𝗻𝗲𝗿𝗴𝘆",
        "☕ 𝗖𝗮𝗹𝗺 𝘀𝘁𝗮𝗿𝘁, 𝘄𝗮𝗿𝗺 𝗰𝘂𝗽 & 𝗰𝗹𝗲𝗮𝗿 𝗺𝗶𝗻𝗱",
        "🌤️ 𝗤𝘂𝗶𝗲𝘁 𝗱𝗮𝘄𝗻 𝗵𝗼𝘂𝗿𝘀 & 𝗴𝗲𝗻𝘁𝗹𝗲 𝗽𝗮𝗰𝗲",
    ],
    "afternoon": [
        "☀️ 𝗠𝗶𝗱𝗱𝗮𝘆 𝗴𝗹𝗼𝘄 & 𝘀𝘁𝗲𝗮𝗱𝘆 𝗺𝗼𝗺𝗲𝗻𝘁𝘂𝗺",
        "🍃 𝗦𝗺𝗼𝗼𝘁𝗵 𝗮𝗳𝘁𝗲𝗿𝗻𝗼𝗼𝗻 𝗳𝗹𝗼𝘄 & 𝗴𝗼𝗼𝗱 𝘃𝗶𝗯𝗲𝘀",
        "🌈 𝗕𝗿𝗶𝗴𝗵𝘁 𝗵𝗼𝘂𝗿𝘀 & 𝗳𝗼𝗰𝘂𝘀𝗲𝗱 𝗲𝗻𝗲𝗿𝗴𝘆",
    ],
    "evening": [
        "🌇 𝗚𝗼𝗹𝗱𝗲𝗻 𝗱𝘂𝘀𝗸 & 𝗺𝗲𝗹𝗹𝗼𝘄 𝗮𝘁𝗺𝗼𝘀𝗽𝗵𝗲𝗿𝗲",
        "🌆 𝗧𝘄𝗶𝗹𝗶𝗴𝗵𝘁 𝘀𝗲𝘁𝘁𝗹𝗶𝗻𝗴 𝗶𝗻 𝘄𝗶𝘁𝗵 𝗰𝗮𝗹𝗺 𝗺𝗼𝗼𝗱𝘀",
        "🎐 𝗘𝘃𝗲𝗻𝗶𝗻𝗴 𝗯𝗿𝗲𝗲𝘇𝗲 & 𝗿𝗲𝗹𝗮𝘅𝗲𝗱 𝗿𝗵𝘆𝘁𝗵𝗺",
    ],
    "night": [
        "🌙 𝗟𝗮𝘁𝗲 𝗻𝗶𝗴𝗵𝘁 𝗾𝘂𝗶𝗲𝘁 & 𝗰𝗼𝘇𝘆 𝗳𝗼𝗰𝘂𝘀",
        "🌌 𝗦𝘁𝗮𝗿𝗹𝗶𝘁 𝘀𝘁𝗶𝗹𝗹𝗻𝗲𝘀𝘀 & 𝗱𝗲𝗲𝗽 𝘁𝗵𝗼𝘂𝗴𝗵𝘁𝘀",
        "🕯️ 𝗠𝗶𝗱𝗻𝗶𝗴𝗵𝘁 𝗰𝗮𝗹𝗺 & 𝗽𝗲𝗮𝗰𝗲𝗳𝘂𝗹 𝗵𝗼𝘂𝗿𝘀",
    ],
}


def get_colombo_hour() -> int:
    return datetime.now(TIME_ZONE).hour


def get_colombo_time_string() -> str:
    return datetime.now(TIME_ZONE).strftime("%I:%M %p")


def get_current_phrase() -> str:
    hour = get_colombo_hour()

    if 5 <= hour < 12:
        phrases = BIO_PHRASES["morning"]
    elif 12 <= hour < 17:
        phrases = BIO_PHRASES["afternoon"]
    elif 17 <= hour < 21:
        phrases = BIO_PHRASES["evening"]
    else:
        phrases = BIO_PHRASES["night"]

    index = int(time.time() // BIO_INTERVAL_SECONDS) % len(phrases)
    return phrases[index]


def get_guild_stats(bot: commands.Bot):
    total_members = 0
    online_members = 0
    voice_members = 0

    for guild in bot.guilds:
        for member in guild.members:
            if member.bot:
                continue
            total_members += 1
            if member.status in (
                discord.Status.online,
                discord.Status.idle,
                discord.Status.dnd,
            ):
                online_members += 1

        for channel in list(guild.voice_channels) + list(guild.stage_channels):
            for member in channel.members:
                if not member.bot:
                    voice_members += 1

    return total_members, online_members, voice_members


class Profile(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.state_index = 0
        self.type_index = 0
        self.last_bio_text = None
        self.last_logged_state = None
        self.last_logged_type = None

    async def cog_load(self):
        self.state_loop.start()
        self.type_loop.start()
        self.bio_loop.start()

    async def cog_unload(self):
        self.state_loop.cancel()
        self.type_loop.cancel()
        self.bio_loop.cancel()

    async def update_presence(self, reason="update"):
        try:
            if self.bot.user is None:
                return

            total, online, voice = get_guild_stats(self.bot)
            now_time = get_colombo_time_string()

            states = [
                f"🟢ᴏɴʟɪɴᴇ : {online}",
                f"👥ᴍᴇᴍʙᴇʀs : {total}",
                f"🔊ᴠᴏɪᴄᴇ : {voice}",
                f"🕰️ᴛɪᴍᴇ : {now_time}",
            ]

            current_state = states[self.state_index % len(states)]
            current_type = ACTIVITY_TYPES[self.type_index % len(ACTIVITY_TYPES)]
            current_type_name = ACTIVITY_TYPE_NAMES.get(current_type, str(current_type))

            activity_kwargs = {
                "name": "𝐶𝑟𝑒𝑎𝑡𝑒 𝑏𝑦 𝑆ℎ𝑒𝑣𝑜 ۶ৎ",
                "type": current_type,
                "state": current_state,
            }
            if current_type == discord.ActivityType.streaming:
                activity_kwargs["url"] = STREAMING_URL

            await self.bot.change_presence(
                status=discord.Status.online,
                activity=discord.Activity(**activity_kwargs),
            )

            if self.last_logged_state is not None and self.last_logged_state != current_state:
                print(f"🔄 State mode switched! -> {current_state}")
            if self.last_logged_type is not None and self.last_logged_type != current_type_name:
                print(f"🔁 Typing mode switched! -> {current_type_name}")

            print(
                f'[{get_colombo_time_string()}] ({reason}) Presence -> '
                f'State: "{current_state}" | Type: "{current_type_name}"'
            )

            self.last_logged_state = current_state
            self.last_logged_type = current_type_name

        except Exception as error:
            print(f"❌ Error updating bot presence: {error}")

    async def update_bio(self):
        try:
            bio_text = "\n".join(
                [
                    "𝗧𝗵𝗲 𝗢𝗳𝗳𝗶𝗰𝗶𝗮𝗹 𝗢𝗻𝗹𝗶𝗻𝗲.𝗹𝗸 𝗗𝗶𝘀𝗰𝗼𝗿𝗱 𝗕𝗢𝗧.",
                    get_current_phrase(),
                ]
            )

            if bio_text == self.last_bio_text:
                return

            await self.bot.http.request(
                Route("PATCH", "/applications/@me"),
                json={"description": bio_text},
            )

            self.last_bio_text = bio_text
            print("✅ Bot bio updated successfully!")

        except Exception as error:
            print(f"❌ An error occurred while updating the bio: {error}")

    # හැම තත්පර 20කට වරක් state එක මාරු වෙනවා
    @tasks.loop(seconds=20)
    async def state_loop(self):
        if self.state_loop.current_loop == 0:
            await self.update_presence("initial")
            return
        self.state_index = (self.state_index + 1) % 4
        await self.update_presence("state-interval")

    # හැම මිනිත්තු 2කට වරක් activity type එක මාරු වෙනවා
    @tasks.loop(minutes=2)
    async def type_loop(self):
        if self.type_loop.current_loop == 0:
            return
        self.type_index = (self.type_index + 1) % len(ACTIVITY_TYPES)
        await self.update_presence("type-interval")

    # හැම මිනිත්තු 15කට වරක් bio එක update වෙනවා
    @tasks.loop(minutes=15)
    async def bio_loop(self):
        await self.update_bio()

    @state_loop.before_loop
    @type_loop.before_loop
    @bio_loop.before_loop
    async def wait_for_bot(self):
        await self.bot.wait_until_ready()


class QuickCommands(commands.Cog):
    """Profile eke 'Commands' tags 5 pennanna one slash commands."""

    def __init__(self, bot):
        self.bot = bot
        self.synced = False

    @commands.Cog.listener()
    async def on_ready(self):
        # Restart ekakata parak witharak sync wenawa
        if self.synced:
            return
        try:
            await self.bot.tree.sync()
            self.synced = True
            print("✅ Slash commands synced!")
        except Exception as error:
            print(f"❌ Slash sync error: {error}")

    @app_commands.command(name="play", description="Play a song")
    @app_commands.describe(query="Song name or link")
    async def play(self, interaction: discord.Interaction, query: str):
        await interaction.response.send_message(f"🎵 Playing: {query}")

    @app_commands.command(name="skip", description="Skip the current song")
    async def skip(self, interaction: discord.Interaction):
        await interaction.response.send_message("⏭️ Skipped!")

    @app_commands.command(name="stop", description="Stop the music")
    async def stop(self, interaction: discord.Interaction):
        await interaction.response.send_message("⏹️ Stopped!")

    @app_commands.command(name="leave", description="Leave the voice channel")
    async def leave(self, interaction: discord.Interaction):
        await interaction.response.send_message("👋 Left the voice channel!")

    @app_commands.command(name="join", description="Join your voice channel")
    async def join(self, interaction: discord.Interaction):
        await interaction.response.send_message("✅ Joined the voice channel!")


async def setup(bot):
    await bot.add_cog(Profile(bot))
    await bot.add_cog(QuickCommands(bot))
