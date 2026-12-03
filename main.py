import os
import asyncio
import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.presences = True

bot = commands.Bot(command_prefix="!", intents=intents)


async def load_folder(folder):
    for filename in os.listdir(folder):
        if filename.endswith(".py") and not filename.startswith("_"):
            await bot.load_extension(f"{folder}.{filename[:-3]}")
            print(f"Loaded {folder}/{filename}")


async def setup_hook():
    await bot.tree.sync()
    print("Slash commands synced")
bot.setup_hook = setup_hook


async def main():
    async with bot:
        await load_folder("commands")
        await load_folder("events")
        await bot.start(TOKEN)


asyncio.run(main())
