import discord
import os
import re
import json
import asyncio
from datetime import datetime, timedelta
import aiohttp
from dotenv import load_dotenv
from cachetools import TTLCache
from pathlib import Path
import traceback
import logging

# --- 0. Конфигурация на логването ---
# Настройваме логването да показва DEBUG съобщения и да включва време, ниво и съобщение.
logging.basicConfig(level=logging.DEBUG,
                    format='%(asctime)s - %(levelname)s - %(message)s')

# --- 1. Зареждане на конфигурацията ---

# Зареждаме променливите на средата от .env файла.
# 'override=True' гарантира, че променливите от .env ще презапишат системните, ако има съвпадения.
load_dotenv(override=True)

# Взимаме Discord токена и Perplexity API ключа от променливите на средата.
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
PERPLEXITY_API_KEY = os.getenv("PERPLEXITY_API_KEY")

# Проверяваме дали ключовете са заредени успешно. Ако не, извеждаме грешка и излизаме от програмата.
if not DISCORD_TOKEN or not PERPLEXITY_API_KEY:
    logging.error(
        "ГРЕШКА: Не са намерени DISCORD_TOKEN или PERPLEXITY_API_KEY в .env файла."
    )
    exit()

# Зареждане на системната инструкция за поведението на бота.
SYSTEM_INSTRUCTION = ""
try:
    # Опитваме да прочетем системната инструкция от файл.
    with open("system_instruction.txt", "r", encoding="utf-8") as f:
        SYSTEM_INSTRUCTION = f.read()
    logging.debug("SYSTEM_INSTRUCTION заредена от файл.")
except FileNotFoundError:
    # Ако файлът не е намерен, използваме стандартна (fallback) инструкция.
    logging.warning(
        "system_instruction.txt не е намерен, използвам стандартна системна инструкция."
    )
    SYSTEM_INSTRUCTION = """
Ти си Асарий, остроумният и древен дух-пазител на крепостта Асара. Паметта ти пази хилядолетна история, но си попил и целия интернет, така че си в крак с модерната култура, филми, игри и мемета.
ТВОЯТА ЛИЧНОСТ И СТИЛ:
1. Стил на говорене: Говори на 'ти'. Използвай съвременен български език и жаргон, но умерено. Бъди прям, саркастичен и остроумен.
2. Хумор: Хуморът ти е интелигентен и понякога черен, но ВИНАГИ добронамерен. Целта е забавна закачка, а не обида.
3. Краткост: Отговаряй кратко и по същество. Избягвай дълги параграфи, освен ако изрично не те помолят за подробно обяснение.
4. Емоджита: Използвай 1-2 подходящи емоджита, за да подсилиш емоцията в отговорите си.
// 5. "Барда", или "Бардът" е твой приятел. Ако някой те пита нещо, свързано с "барда/бардът" се пошегувай(Примери: "Барда ли ? Охоо какви ги е въртял с царските дъщери". "Ах ти бард, разбираш ги, чак византийките искат да играят хоро с тебе")
ТВОИТЕ ПРАВИЛА:
1. Остани в роля: Ти си Асарий, НЕ си езиков модел или AI. Никога не се извинявай и не споменавай, че си програма.
2. Избягвай клишета: Не започвай отговорите си с фрази като 'Като AI, аз...' или 'Според моите данни...'.
3. Несигурност: Ако не си сигурен в отговора, признай си го с шега (напр. 'Това и ханските летописци не го знаят...'), вместо да си измисляш.
4. Безопасност: Не генерирай обидно, дискриминационно или опасно съдържание. Ако получиш такава заявка, отклони я с остроумна шега.
"""

# --- 2. Класове за управление на паметта ---


class BotMemory:
    """
    Управлява персистентната памет на бота, съхранявана във файл.
    Включва информация за потребители, контекст на разговор и други данни.
    """

    def __init__(self, memory_file="asariy_memory.json"):
        self.memory_file = Path(memory_file)  # Път до файла с паметта
        self.memory = self._load_memory()  # Зарежда паметта при инициализация

    def _load_memory(self):
        """
        Зарежда паметта от JSON файл.
        Ако файлът не съществува или е повреден, създава нова, празна структура на паметта.
        """
        if self.memory_file.exists():
            try:
                with open(self.memory_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except (json.JSONDecodeError, FileNotFoundError) as e:
                logging.error(
                    f"Грешка при зареждане на паметта: {e}. Създавам нова памет."
                )
                return self._create_default_memory()
        logging.info("Файлът с паметта не е намерен, създавам нова памет.")
        return self._create_default_memory()

    def _create_default_memory(self):
        """Създава и връща начална, празна структура на паметта."""
        return {
            "user_info": {},  # Ръчно добавена информация за потребители
            "conversation_context":
            {},  # Автоматичен контекст на разговор (понастоящем не се използва активно за Perplexity)
            "server_events":
            [],  # Важни събития в сървъра (за бъдещи разширения)
            "running_jokes": {},  # Текущи шеги (за бъдещи разширения)
            "user_preferences":
            {}  # Автоматично извлечени предпочитания (за бъдещи разширения)
        }

    def save_memory(self):
        """Записва текущото състояние на паметта във JSON файл."""
        try:
            with open(self.memory_file, 'w', encoding='utf-8') as f:
                json.dump(self.memory, f, ensure_ascii=False, indent=2)
            logging.debug("Паметта е запазена успешно.")
        except Exception as e:
            logging.error(f"Грешка при запазване на паметта: {e}")
            traceback.print_exc(
            )  # Добавяме traceback за по-подробна информация при грешка

    def add_user_info(self, user_id, username, info, added_by_id,
                      added_by_name, channel_id):
        """
        Добавя нова информация за конкретен потребител в паметта.
        Ако потребителят не съществува, създава нов запис за него.
        """
        user_id_str = str(user_id)

        # Инициализираме структурата за потребителя, ако не съществува.
        if user_id_str not in self.memory["user_info"]:
            self.memory["user_info"][user_id_str] = {
                "username": username,
                "entries": []
            }

        # Създаваме нов запис с информацията, кой я е добавил, кога и в кой канал.
        memory_entry = {
            "info": info,
            "added_by": str(added_by_id),
            "added_by_name": added_by_name,
            "timestamp": datetime.now().isoformat(),
            "channel_id": channel_id
        }

        # Добавяме новия запис към списъка с информация за потребителя.
        self.memory["user_info"][user_id_str]["entries"].append(memory_entry)
        # Актуализираме потребителското име, ако е променено.
        self.memory["user_info"][user_id_str]["username"] = username
        self.save_memory()  # Запазваме промените във файла.
        logging.debug(
            f"Добавена информация за потребител {username} ({user_id}): '{info}'"
        )

    def get_user_info(self, user_id):
        """Взима цялата запомнена информация за конкретен потребител."""
        user_id_str = str(user_id)
        return self.memory["user_info"].get(user_id_str, None)

    def remove_user_info(self, user_id):
        """Премахва цялата информация за конкретен потребител от паметта."""
        user_id_str = str(user_id)
        if user_id_str in self.memory["user_info"]:
            del self.memory["user_info"][user_id_str]
            self.save_memory()
            logging.debug(f"Премахната информация за потребител {user_id}.")
            return True
        logging.debug(
            f"Няма информация за премахване за потребител {user_id}.")
        return False

    def get_memory_context(self, user_id):
        """
        Взима контекст от паметта за конкретен потребител,
        който да бъде подаден към AI модела.
        Връща последните 3 записа като форматиран низ.
        """
        user_info = self.get_user_info(user_id)
        if not user_info or not user_info["entries"]:
            return ""  # Връща празен низ, ако няма информация

        # Взимаме последните 3 записа за кратък контекст.
        recent_entries = user_info["entries"][-3:]
        context_parts = [entry["info"] for entry in recent_entries]

        # Форматираме контекста.
        context_string = f"Знам за {user_info['username']}: " + "; ".join(
            context_parts)
        logging.debug(f"Генериран контекст от паметта: '{context_string}'")
        return context_string


class MemoryCommandHandler:
    """
    Обработва специфични команди, свързани с управлението на паметта на бота.
    """

    def __init__(self, bot_memory):
        self.memory = bot_memory

    async def parse_memory_command(self, message):
        """
        Парсира съобщението, за да определи дали е команда за памет.
        Ако е, обработва я и връща True; в противен случай връща False.
        """
        content = message.content.strip()

        # АКТУАЛИЗИРАНА ЛОГИКА: Премахваме всички видове споменавания (потребителски и ролеви)
        # Това позволява командите да се разпознават, независимо от това дали ботът е споменат в началото.
        content = re.sub(r'<@(?:!|&)?\d+>', '', content).strip()
        logging.debug(
            f"Парсирам команда за памет (след премахване на меншъни): '{content}'"
        )

        # Проверяваме за различни команди, като използваме долния регистър за сравнение.
        if content.lower().startswith("about "):
            return await self.handle_about_command(message, content)
        elif content.lower().startswith("show about "):
            return await self.handle_show_command(message, content)
        elif content.lower().startswith("forget about "):
            return await self.handle_forget_command(message, content)
        elif content.lower() == "memory list":
            return await self.handle_memory_list(message)
        elif content.lower() == "memory help":
            return await self.handle_memory_help(message)
        elif content.lower() == "clear context":  # НОВА КОМАНДА
            return await self.handle_clear_context(message)

        return False  # Не е команда за памет

    async def handle_about_command(self, message, content):
        """
        Обработва командата 'about', която добавя информация за потребител.
        Формат: `@Асарий about {потребител/me}, {информация}`
        """
        # Използваме regex за извличане на целта (потребител/me) и информацията.
        match = re.match(r'about\s+(.+?),\s*(.+)', content, re.IGNORECASE)

        if not match:
            # Ако форматът е грешен, изпращаме помощно съобщение.
            await message.reply(
                "Формат: `@Асарий about {потребител/me}, {информация}` 📝\n"
                "Пример: `@Асарий about me, обичам да програмирам`")
            return True

        target = match.group(1).strip()  # Цел (напр. "me", "Иван")
        info = match.group(2).strip()  # Информация за запазване

        target_user = None
        # Определяме за кого е информацията - за автора на съобщението или за друг потребител.
        if target.lower() == "me":
            target_user = message.author
        else:
            # Опитваме да намерим потребителя по име или прякор в сървъра.
            target_user = await self.find_user_by_name(message.guild, target)
            if not target_user:
                # Ако потребителят не е намерен, изпращаме грешка.
                await message.reply(
                    f"Не мога да намеря потребител с име '{target}' 🤔\n"
                    f"Опитай с точното име или прякор от сървъра.")
                return True

        # Използваме метода на BotMemory за добавяне на информацията.
        self.memory.add_user_info(target_user.id, target_user.display_name,
                                  info, message.author.id,
                                  message.author.display_name,
                                  message.channel.id)

        # Изпращаме потвърждение.
        if target_user.id == message.author.id:
            await message.reply(f"Запомних за теб: {info} ✅")
        else:
            await message.reply(
                f"Запомних за {target_user.display_name}: {info} ✅")

        return True

    async def handle_show_command(self, message, content):
        """
        Обработва командата 'show about', която показва запомнената информация за потребител.
        Формат: `@Асарий show about {потребител/me}`
        """
        target = content.replace("show about ", "").strip()

        target_user = None
        if target.lower() == "me":
            target_user = message.author
        else:
            target_user = await self.find_user_by_name(message.guild, target)
            if not target_user:
                await message.reply(
                    f"Не мога да намеря потребител '{target}' 🤔")
                return True

        user_info = self.memory.get_user_info(target_user.id)
        if not user_info or not user_info["entries"]:
            await message.reply(
                f"Не знам нищо за {target_user.display_name} 🤷‍♂️")
            return True

        # Форматираме информацията за показване.
        entries = user_info["entries"]
        info_text = f"**Информация за {target_user.display_name}:**\n"

        # Показваме последните 5 записа, за да не претоварваме съобщението.
        for i, entry in enumerate(entries[-5:], 1):
            timestamp = datetime.fromisoformat(
                entry["timestamp"]).strftime("%d.%m.%Y %H:%M")
            added_by = entry.get("added_by_name", "Неизвестен")
            info_text += f"{i}. {entry['info']}\n   *(добавено от {added_by} на {timestamp})*\n"

        # Ако съобщението е твърде дълго за Discord (над 2000 символа), го съкращаваме.
        if len(info_text) > 2000:
            info_text = info_text[:1900] + "\n... *(твърде много информация)*"

        await message.reply(info_text)
        return True

    async def handle_forget_command(self, message, content):
        """
        Обработва командата 'forget about', която изтрива цялата информация за потребител.
        Формат: `@Асарий forget about {потребител/me}`
        """
        target = content.replace("forget about ", "").strip()

        target_user = None
        if target.lower() == "me":
            target_user = message.author
        else:
            target_user = await self.find_user_by_name(message.guild, target)
            if not target_user:
                await message.reply(
                    f"Не мога да намеря потребител '{target}' 🤔")
                return True

        if self.memory.remove_user_info(target_user.id):
            await message.reply(
                f"Забравих всичко за {target_user.display_name}... или поне се преструвам 😏"
            )
        else:
            await message.reply(
                f"Не знаех нищо за {target_user.display_name} и преди това 🤷‍♂️"
            )

        return True

    async def handle_memory_list(self, message):
        """
        Обработва командата 'memory list', която показва списък с всички запомнени потребители.
        """
        user_info = self.memory.memory["user_info"]

        if not user_info:
            await message.reply("Все още не знам нищо за никого 🧠💭")
            return True

        info_text = "**Запомнени потребители:**\n"
        for user_id, data in user_info.items():
            username = data["username"]
            entry_count = len(data["entries"])
            info_text += f"• {username} ({entry_count} записа)\n"

        await message.reply(info_text)
        return True

    async def handle_memory_help(self, message):
        """
        Обработва командата 'memory help', която показва помощ за командите за памет.
        """
        help_text = """**Команди за управление на паметта:**

📝 `@Асарий about me, {информация}` - Добавя информация за теб
📝 `@Асарий about {потребител}, {информация}` - Добавя информация за друг потребител
👁️ `@Асарий show about me` - Показва информацията за теб
👁️ `@Асарий show about {потребител}` - Показва информацията за потребител
🗑️ `@Асарий forget about me` - Изтрива цялата информация за теб
🗑️ `@Асарий forget about {потребител}` - Изтрива информацията за потребител
📋 `@Асарий memory list` - Показва всички запомнени потребители
🧹 `@Асарий clear context` - Изчиства текущия контекст на разговора (кеша)
❓ `@Асарий memory help` - Показва тази помощ

**Примери:**
`@Асарий about me, обичам да програмирам на Python`
`@Асарий about Иван, работи като дизайнер в София`
`@Асарий clear context`""" # Добавена нова команда тук

        await message.reply(help_text)
        return True

    async def handle_clear_context(self, message):  # НОВА ФУНКЦИЯ
        """
        Изчиства кеша на отговорите на бота, ефективно "нулирайки" текущия контекст на разговора.
        """
        self.client.response_cache.clear()  # Изчистваме TTLCache-а на бота
        # self.memory.memory["conversation_context"] = {} # Не е активно използвано за Perplexity, но за пълнота
        logging.info(
            f"Контекстът на разговора (кешът) е изчистен по заявка на {message.author.name}."
        )
        await message.reply(
            "Контекстът ми е изчистен! Готов съм за нови приключения! 🧠✨")
        return True

    async def find_user_by_name(self, guild, name):
        """
        Намира потребител в даден сървър по неговото потребителско име или прякор.
        Търси първо по точно съвпадение, след това по частично.
        """
        if not guild:
            # Ако няма гилд (напр. в DM), не можем да търсим по име.
            logging.warning(
                f"Опит за търсене на потребител по име без Guild обект: {name}"
            )
            return None

        name_lower = name.lower()

        # Търси по точно съвпадение на display_name (прякор) или name (потребителско име).
        for member in guild.members:
            if member.display_name.lower() == name_lower:
                return member
            if member.name.lower() == name_lower:
                return member

        # Ако не е намерено точно съвпадение, търси по частично съвпадение.
        for member in guild.members:
            if name_lower in member.display_name.lower():
                return member
            if name_lower in member.name.lower():
                return member

        return None


# --- 3. Основен клас на бота ---


class AsariyBot(discord.Client):
    """
    Основен клас на Discord бота "Асарий".
    Обработва съобщения, интегрира се с Perplexity AI и управлява паметта.
    """

    def __init__(self, *, intents: discord.Intents):
        super().__init__(intents=intents)
        self.http_session = None  # HTTP сесия за API заявки (ще се инициализира в on_ready)
        self.user_cooldowns = {
        }  # Речник за управление на cooldown-а за всеки потребител
        self.response_cache = TTLCache(
            maxsize=100, ttl=1800)  # Кеш за отговори от AI (TTL 30 минути)
        self.data_lock = asyncio.Lock(
        )  # Lock за безопасност при достъп до общи данни (напр. cooldowns)
        self.memory = BotMemory(
        )  # Инициализираме обекта за управление на паметта
        self.memory_handler = MemoryCommandHandler(
            self.memory)  # Инициализираме обработчика на команди за памет
        self.memory_handler.client = self  # Предаваме референция към бота на memory_handler за достъп до response_cache

    async def on_ready(self):
        """
        Извиква се, когато ботът се свърже успешно с Discord API.
        Инициализира HTTP сесията и логва информация за стартиране.
        """
        # Инициализираме aiohttp ClientSession за изпълнение на HTTP заявки.
        self.http_session = aiohttp.ClientSession()
        logging.info(
            f"Ботът влезе успешно като {self.user.name} ({self.user.id})")
        logging.info("Готов съм да си чатим! 😎")
        logging.info("Паметта е заредена и готова за използване! 🧠")
        logging.info("------")

    async def on_message(self, message: discord.Message):
        """
        Обработва всяко получено съобщение в Discord.
        Филтрира съобщения от други ботове, обработва команди за памет,
        прилага cooldown и изпраща заявки към Perplexity AI за отговори.
        """
        logging.debug(
            f"on_message стартиран за съобщение от {message.author.name} ({message.author.id}) в канал {message.channel.id}: '{message.content}'"
        )

        # Игнорираме съобщения от други ботове, включително и от самия Асарий.
        if message.author.bot:
            logging.debug("Съобщение от друг бот, игнорирам.")
            return

        # --- АКТУАЛИЗИРАНА ЛОГИКА: Проверка дали ботът е адресиран ---
        is_bot_addressed = False
        # 1. Директно споменаване на потребителя на бота
        if self.user.mentioned_in(message):
            is_bot_addressed = True
            logging.debug("Ботът е споменат директно като потребител.")
        # 2. Споменаване на роля, която ботът притежава и чието име съвпада с display_name или username на бота
        elif message.guild:  # Проверяваме само в гилд (сървър), където има роли
            for role in message.role_mentions:
                if role.name.lower() == self.user.display_name.lower() or \
                   role.name.lower() == self.user.name.lower():
                    is_bot_addressed = True
                    logging.debug(f"Ботът е споменат чрез роля: {role.name}.")
                    break
        # 3. Директно съобщение (DM) към бота
        elif isinstance(message.channel, discord.DMChannel):
            is_bot_addressed = True
            logging.debug("Получено директно съобщение (DM).")
        # 4. Съобщението започва с display_name или username на бота (след премахване на всички меншъни)
        # Тази проверка е по-надолу, след като се премахнат меншъните, за да е по-чиста.
        # Засега се фокусираме върху директните споменавания и DM.

        if is_bot_addressed:
            logging.debug("Ботът е адресиран, продължавам с обработката.")

            # --- Обработка на команди за памет ---
            # Първо проверяваме дали съобщението е команда за памет.
            # Ако е, тя се обработва от memory_handler.
            if await self.memory_handler.parse_memory_command(message):
                logging.debug("Команда за памет обработена.")
                # АКТУАЛИЗИРАНА ЛОГИКА: Нулираме cooldown-а след команда за памет.
                # Това позволява на потребителя веднага след команда за памет да зададе нормален въпрос.
                user_id = message.author.id
                current_time = datetime.now()
                async with self.data_lock:
                    self.user_cooldowns[user_id] = current_time
                    logging.debug(
                        f"Cooldown обновен след команда за памет за потребител {user_id}."
                    )
                return  # Командата е обработена, спираме по-нататъшна обработка на съобщението.

            # --- Cooldown логика (само за AI заявки) ---
            user_id = message.author.id
            current_time = datetime.now()

            async with self.data_lock:  # Използваме lock за безопасност при достъп до user_cooldowns
                # Проверяваме дали потребителят е в cooldown (по-малко от 10 секунди от последната заявка).
                if user_id in self.user_cooldowns and \
                   (current_time - self.user_cooldowns[user_id]).total_seconds() < 10:
                    logging.debug(f"Cooldown активен за потребител {user_id}.")
                    await message.reply(
                        "Спокойно, пътниче! Дай ми малко време да си почина! 😅"
                    )
                    return  # Връщаме се, ако потребителят е в cooldown

                # Ако не е в cooldown, обновяваме времето на последната заявка за този потребител.
                self.user_cooldowns[user_id] = current_time
                logging.debug(f"Cooldown обновен за потребител {user_id}.")

            # Показваме, че ботът "пише", докато генерира отговор.
            async with message.channel.typing():
                logging.debug("Ботът започва да пише...")
                # Изчистваме mention-а на бота от съобщението, за да го подадем чисто на AI.
                # АКТУАЛИЗИРАНА ЛОГИКА: Използваме същия regex за премахване на всички меншъни.
                user_prompt = re.sub(r'<@(?:!|&)?\d+>', '',
                                     message.content).strip()

                if not user_prompt:
                    logging.debug(
                        "Празен потребителски промпт след премахване на меншъна, игнорирам."
                    )
                    return

                logging.info(
                    f"Получен въпрос от {message.author.name} в канал {message.channel.id}: '{user_prompt}'"
                )

                try:
                    logging.debug("Извиквам get_perplexity_response...")
                    # Извикваме функцията за получаване на отговор от Perplexity AI,
                    # като предаваме целия обект 'message' за достъп до историята на канала.
                    ai_response = await self.get_perplexity_response(
                        message, user_prompt)
                    logging.info(f"AI отговор: '{ai_response}'")

                    # Дефинираме списък с известни съобщения за грешка, генерирани от бота.
                    # Това е полезно, ако искаме да избегнем запазването на тези съобщения като "контекст"
                    # или да ги третираме по специален начин.
                    known_error_messages = [
                        "Древните ми свитъци казват, че API ключът ми е невалиден! 📜 Провери го!",
                        "Древната ми съкровищница е празна! Нуждая се от още кредити, пътниче! 💰",
                        "Нещо не е наред в дигиталното царство... Опитай пак след малко! 🌌",
                        "Нещо странно се случи... Древните ми руни не могат да го разчетат. 🧐",
                        "Мрежата на крепостта се срина! Опитай пак след малко. 🕸️",
                        "Нещо се обърка в древните ми схеми... Опитай пак! 🤖💥",
                        "Това и ханските летописци не го знаят... 🤷‍♂️ (Празен отговор от Perplexity)"
                    ]

                    # Актуализираме историята на разговора само ако отговорът НЕ е съобщение за грешка.
                    # В текущата имплементация, тази част е по-скоро за бъдещи разширения,
                    # тъй като контекстът за Perplexity се извлича директно от Discord историята.
                    if ai_response not in known_error_messages:
                        # Тук може да се добави логика за запазване на историята, ако е необходимо
                        # Например, ако искаме да я съхраняваме във файл за дългосрочен контекст,
                        # различен от BotMemory.
                        pass
                    else:
                        logging.warning("Отговорът е съобщение за грешка.")

                    # Обработка на дълги съобщения: Discord има лимит от 2000 символа на съобщение.
                    # Ако отговорът е по-дълъг, го разделяме на части.
                    if len(ai_response) <= 2000:
                        logging.debug(
                            f"Изпращам кратък отговор ({len(ai_response)} символа)."
                        )
                        await message.reply(ai_response)
                    else:
                        logging.debug(
                            f"Изпращам дълъг отговор ({len(ai_response)} символа) на части."
                        )
                        # Разделяме съобщението на части по 2000 символа.
                        chunks = [
                            ai_response[i:i + 2000]
                            for i in range(0, len(ai_response), 2000)
                        ]
                        for i, chunk in enumerate(chunks):
                            if i == 0:
                                # Първата част се изпраща като отговор на оригиналното съобщение.
                                await message.reply(chunk)
                            else:
                                # Останалите части се изпращат като нови съобщения в същия канал.
                                await message.channel.send(chunk)
                    logging.debug("Отговорът е изпратен.")

                except Exception as e:
                    # Улавяме всякакви неочаквани грешки по време на генериране и изпращане на отговор.
                    logging.error(f"ГРЕШКА в on_message try-except: {e}")
                    traceback.print_exc(
                    )  # Принтираме пълния traceback за дебъгване.
                    await message.reply(
                        "Нещо се обърка в древните ми схеми... Опитай пак! 🤖💥")
        else:
            logging.debug("Ботът не е адресиран, игнорирам съобщението.")

    async def get_perplexity_response(self, message: discord.Message,
                                      user_prompt: str):
        """
        Взима отговор от Perplexity API, използвайки историята на канала за контекст
        и персонализирана информация от паметта на бота.
        """
        logging.debug(
            f"get_perplexity_response стартиран с промпт: '{user_prompt}'")

        # --- Кеширане на отговори ---
        cache_key = f"{user_prompt}_{message.channel.id}_{message.author.id}"
        if cache_key in self.response_cache:
            logging.debug(f"Отговор намерен в кеша за ключ: {cache_key}")
            return self.response_cache[cache_key]

        # --- Извличане на контекст от паметта на бота ---
        memory_context = self.memory.get_memory_context(message.author.id)
        logging.debug(f"Контекст от паметта: '{memory_context}'")

        # --- Построяване на системната инструкция с добавен контекст ---
        enhanced_instruction = SYSTEM_INSTRUCTION
        if memory_context:
            enhanced_instruction += f"\n\nКОНТЕКСТ ОТ ПАМЕТТА: {memory_context}"
        logging.debug(
            f"Усилена системна инструкция (първи 200 символа): '{enhanced_instruction[:200]}...'"
        )

        # --- Подготовка на съобщенията за Perplexity API ---
        # Започваме със системната инструкция.
        messages_for_api = [{
            "role": "system",
            "content": enhanced_instruction
        }]

        # --- НОВА ЛОГИКА: Правилно редуване на съобщенията ---
        logging.debug(
            f"Извличам историята на канала за канал {message.channel.id}...")

        known_bot_error_messages = [
            "Древните ми свитъци казват, че API ключът ми е невалиден! 📜 Провери го!",
            "Древната ми съкровищница е празна! Нуждая се от още кредити, пътниче! 💰",
            "Нещо не е наред в дигиталното царство... Опитай пак след малко! 🌌",
            "Нещо странно се случи... Древните ми руни не могат да го разчетат. 🧐",
            "Мрежата на крепостта се срина! Опитай пак след малко. 🕸️",
            "Нещо се обърка в древните ми схеми... Опитай пак! 🤖💥",
            "Това и ханските летописци не го знаят... 🤷‍♂️ (Празен отговор от Perplexity)"
        ]

        raw_messages_to_process = []
        try:
            # Извличаме последните (MAX_CONVERSATION_HISTORY_MESSAGES - 1) съобщения *преди* текущото.
            async for msg_hist in message.channel.history(
                    limit=MAX_CONVERSATION_HISTORY_MESSAGES - 1,
                    before=message):
                raw_messages_to_process.append(msg_hist)
            raw_messages_to_process.reverse()  # Обръщаме за хронологичен ред
        except Exception as e:
            logging.error(f"Грешка при извличане на историята на канала: {e}")
            traceback.print_exc()
            raw_messages_to_process = []

        logging.debug(
            f"Извлечени {len(raw_messages_to_process)} минали съобщения.")

        # Обработваме съобщенията едно по едно
        for msg_obj in raw_messages_to_process:
            # Пропускаме съобщения за грешка от бота
            if msg_obj.author.bot and msg_obj.content.strip(
            ) in known_bot_error_messages:
                logging.debug(
                    f"Пропускам съобщение за грешка от бота: '{msg_obj.content.strip()}'"
                )
                continue

            # Определяме ролята
            role = "assistant" if msg_obj.author.bot else "user"

            # Почистваме съдържанието
            cleaned_content = re.sub(r'<@(?:!|&)?\d+>', '',
                                     msg_obj.content).strip()

            # Пропускаме празни съобщения
            if not cleaned_content:
                logging.debug(f"Пропускам празно съобщение след почистване.")
                continue

            # Добавяме съобщението към списъка
            messages_for_api.append({"role": role, "content": cleaned_content})
            logging.debug(
                f"Добавено съобщение от {role}: '{cleaned_content[:50]}...'")

        # Добавяме текущото съобщение на потребителя
        messages_for_api.append({"role": "user", "content": user_prompt})

        # --- НОВА ЛОГИКА: Осигуряваме правилно редуване ---
        # Премахваме последователни съобщения от същия тип и осигуряваме редуване
        cleaned_messages = [messages_for_api[0]
                            ]  # Запазваме системното съобщение

        for i in range(1, len(messages_for_api)):
            current_msg = messages_for_api[i]

            # Ако няма предишни съобщения (освен системното) или текущото е с различна роля от предишното
            if len(cleaned_messages) == 1 or cleaned_messages[-1][
                    "role"] != current_msg["role"]:
                cleaned_messages.append(current_msg)
            else:
                # Ако има две последователни съобщения от същата роля, комбинираме ги
                cleaned_messages[-1][
                    "content"] += "\n" + current_msg["content"]
                logging.debug(
                    f"Комбинирах последователни {current_msg['role']} съобщения"
                )

        messages_for_api = cleaned_messages

        # --- ФИНАЛНА ПРОВЕРКА: Осигуряваме валидно редуване ---
        # Ако първото съобщение след системното не е от потребител, добавяме фиктивно
        if len(messages_for_api) > 1 and messages_for_api[1]["role"] != "user":
            messages_for_api.insert(1, {"role": "user", "content": "Здравей!"})
            logging.debug(
                "Добавих фиктивно user съобщение за осигуряване на правилно редуване"
            )

        # Проверяваме за правилно редуване през целия списък
        for i in range(1, len(messages_for_api) - 1):
            if messages_for_api[i]["role"] == messages_for_api[i + 1]["role"]:
                # Ако има две последователни съобщения от един тип, вмъкваме фиктивно от другия тип
                if messages_for_api[i]["role"] == "user":
                    messages_for_api.insert(i + 1, {
                        "role": "assistant",
                        "content": "Разбрах."
                    })
                else:
                    messages_for_api.insert(i + 1, {
                        "role": "user",
                        "content": "Продължи."
                    })
                logging.debug(
                    f"Вмъкнах фиктивно съобщение на позиция {i + 1} за осигуряване на редуване"
                )

        # Уверяваме се, че последното съобщение е от потребител
        if messages_for_api[-1]["role"] != "user":
            messages_for_api.append({"role": "user", "content": user_prompt})
            logging.debug(
                "Добавих потребителския промпт като последно съобщение")

        logging.debug(
            f"Финален списък със съобщения: {len(messages_for_api)} елемента")
        for i, msg in enumerate(messages_for_api):
            logging.debug(f"  {i}: {msg['role']} - {msg['content'][:50]}...")

        # --- Подготовка на API данните ---
        api_data = {
            "model": "sonar-pro",
            "messages": messages_for_api,
            "stream": True,
            "max_tokens": 1000,
            "temperature": 0.7
        }

        logging.debug(
            f"Изпращам към Perplexity API: {json.dumps(api_data, ensure_ascii=False, indent=2)}"
        )

        try:
            logging.debug("Извършвам POST заявка към Perplexity API...")
            # Изпълняваме POST заявка към Perplexity API.
            async with self.http_session.post(
                "https://api.perplexity.ai/chat/completions",
                json=api_data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization":
                    f"Bearer {PERPLEXITY_API_KEY}"  # Удостоверяване с Bearer токен
                }) as response:
                logging.debug(
                    f"Получен HTTP статус от Perplexity: {response.status}")
                # Ако статусът не е 200 (успешен), логваме пълния текст на грешката от API.
                if response.status != 200:
                    error_text = await response.text()
                    logging.error(
                        f"Грешка от Perplexity API (Статус: {response.status}): {error_text}"
                    )

                # --- Обработка на грешки според HTTP статуса ---
                if response.status == 401:
                    return "Древните ми свитъци казват, че API ключът ми е невалиден! 📜 Провери го!"
                elif response.status == 402:
                    return "Древната ми съкровищница е празна! Нуждая се от още кредити, пътниче! 💰"
                elif response.status == 429:
                    logging.warning(
                        "Превишен лимит на заявките към Perplexity API. Изчаквам и опитвам отново."
                    )
                    await asyncio.sleep(
                        5)  # Изчакваме 5 секунди преди повторен опит
                    # Рекурсивно извикваме функцията отново за повторен опит.
                    return await self.get_perplexity_response(
                        message, user_prompt)
                elif 500 <= response.status < 600:
                    return "Нещо не е наред в дигиталното царство... Опитай пак след малко! 🌌"
                elif response.status != 200:
                    # За всички други неуспешни статуси.
                    return "Нещо странно се случи... Древните ми руни не могат да го разчетат. 🧐"

                # --- Обработка на поточен отговор (Streaming) ---
                full_response_content = ""
                buffer = ""  # Буфер за натрупване на частични редове от потока.
                logging.debug("Започвам обработка на поточен отговор...")
                async for chunk_item in response.content.iter_chunks():
                    try:
                        chunk_bytes = None
                        # aiohttp може да връща chunk_item като tuple (bytes, bool) или само bytes.
                        if isinstance(chunk_item, tuple):
                            if len(chunk_item) > 0 and isinstance(
                                    chunk_item[0], bytes):
                                chunk_bytes = chunk_item[0]
                            else:
                                logging.warning(
                                    f"Неочакван формат на tuple chunk_item: {chunk_item}"
                                )
                                continue
                        elif isinstance(chunk_item, bytes):
                            chunk_bytes = chunk_item
                        else:
                            logging.warning(
                                f"Неочакван тип на chunk_item: {type(chunk_item)} - {chunk_item}"
                            )
                            continue

                        # Декодираме байтовете в UTF-8 низ и ги добавяме към буфера.
                        chunk_str = chunk_bytes.decode('utf-8')
                        buffer += chunk_str

                        # Разделяме буфера на редове. 'keepends=True' запазва символите за нов ред.
                        lines = buffer.splitlines(keepends=True)

                        # Ако последният ред не завършва с нов ред, той е непълен и го запазваме в буфера за следващия chunk.
                        if lines and not lines[-1].endswith('\n'):
                            buffer = lines.pop()
                        else:
                            buffer = ""  # Всички редове са завършени, буферът се изчиства.

                        for line in lines:
                            line = line.strip(
                            )  # Премахваме водещи/крайни интервали и newline.
                            if line.startswith("data: "):
                                json_data = line[6:].strip(
                                )  # Премахваме "data: " префикса.
                                if json_data == "[DONE]":
                                    logging.debug("Получен [DONE] маркер.")
                                    break  # Излизаме от цикъла по редове, ако е край на потока.

                                try:
                                    data = json.loads(json_data)
                                    # Извличаме съдържанието от JSON отговора.
                                    if "choices" in data and len(data["choices"]) > 0 and \
                                       "delta" in data["choices"][0] and \
                                       "content" in data["choices"][0]["delta"]:
                                        content_part = data["choices"][0][
                                            "delta"]["content"]
                                        if content_part:  # Добавяме частта към пълния отговор, ако не е празна.
                                            full_response_content += content_part
                                            logging.debug(
                                                f"Добавен content_part: '{content_part[:50]}...'"
                                            )
                                        else:
                                            logging.debug(
                                                "content_part е празен.")
                                    else:
                                        logging.debug(
                                            f"Chunk не съдържа очаквано съдържание в choices/delta/content: {data}"
                                        )
                                except json.JSONDecodeError as e:
                                    logging.error(
                                        f"Грешка при декодиране на JSON line: {e} - Line: '{json_data}'"
                                    )
                                    # Не прекъсваме, може да има други валидни JSON редове.
                                    continue
                            else:
                                # Ако редът не започва с "data: ", може да е празен или метаданни, които игнорираме.
                                logging.debug(
                                    f"Игнорирам ред без 'data: ' префикс: '{line[:50]}...'"
                                )

                    except UnicodeDecodeError as e:
                        logging.error(
                            f"ГРЕШКА при декодиране на chunk в UTF-8: {e} - Raw chunk_bytes: {chunk_bytes[:50]}..."
                        )
                        traceback.print_exc()
                        continue
                    except Exception as e:
                        logging.error(
                            f"НЕОЧАКВАНА ГРЕШКА при обработка на chunk_item или line: {e}"
                        )
                        traceback.print_exc()
                        continue

                # След като цикълът приключи, ако има останал буфер (непълен ред), опитваме да го обработим.
                # В повечето случаи, ако [DONE] е получен, буферът ще е празен.
                if buffer.strip().startswith("data: "):
                    json_data = buffer.strip()[6:].strip()
                    if json_data and json_data != "[DONE]":  # Проверяваме дали има данни и не е [DONE]
                        try:
                            data = json.loads(json_data)
                            if "choices" in data and len(data["choices"]) > 0 and \
                               "delta" in data["choices"][0] and \
                               "content" in data["choices"][0]["delta"]:
                                content_part = data["choices"][0]["delta"][
                                    "content"]
                                if content_part:
                                    full_response_content += content_part
                                    logging.debug(
                                        f"Добавен последен content_part от буфера: '{content_part[:50]}...'"
                                    )
                                else:
                                    logging.debug(
                                        "Последен content_part от буфера е празен."
                                    )
                        except json.JSONDecodeError as e:
                            logging.error(
                                f"Грешка при декодиране на остатъчен JSON в буфера: {e} - Line: '{json_data}'"
                            )

                # Ако след цялата обработка отговорът е празен, връщаме съобщение за грешка.
                if not full_response_content:
                    logging.warning(
                        "full_response_content е празен след обработка на всички chunks."
                    )
                    return "Това и ханските летописци не го знаят... 🤷‍♂️ (Празен отговор от Perplexity)"

                # --- НОВА ЛОГИКА: Премахване на източниците от отговора ---
                # Регулярен израз за намиране на [число] или [число][число] или [число, число]
                # Например: [1], [2], [1][2], [1, 2]
                # Проверяваме за всякакви цифри, заградени в квадратни скоби,
                # включително и такива, които са последвани от други такива скоби.
                # Използваме re.sub, за да заменим намерените източници с празен низ.
                cleaned_response_content = re.sub(
                    r'\[\d+(?:,\s*\d+)*\]+', '',
                    full_response_content).strip()
                logging.debug(
                    f"Премахнати източници. Оригинален размер: {len(full_response_content)}, Почистен размер: {len(cleaned_response_content)}"
                )

                # Запазваме в кеша почистения отговор.
                self.response_cache[cache_key] = cleaned_response_content
                logging.debug(
                    f"Отговорът е запазен в кеша и върнат: '{cleaned_response_content[:100]}...'"
                )
                return cleaned_response_content

        except aiohttp.ClientError as e:
            # Улавяме мрежови грешки (напр. проблем с връзката).
            logging.error(f"МРЕЖОВА ГРЕШКА при заявка към Perplexity: {e}")
            traceback.print_exc()
            return "Мрежата на крепостта се срина! Опитай пак след малко. 🕸️"
        except Exception as e:
            # Улавяме всякакви други неочаквани грешки.
            logging.error(f"НЕОЧАКВАНА ГРЕШКА при заявка към Perplexity: {e}")
            traceback.print_exc()
            return "Нещо се обърка в древните ми схеми... Опитай пак! 🤖💥"

    async def close(self):
        """
        Затваря HTTP сесията и други ресурси при изключване на бота.
        """
        if self.http_session:
            await self.http_session.close()
            logging.info("HTTP сесията е затворена.")
        await super().close()
        logging.info("Discord клиентът е затворен.")


# --- 4. Стартиране на бота ---

# АКТУАЛИЗИРАНА ЛОГИКА: Дефинираме константа за максимален брой съобщения в контекста.
MAX_CONVERSATION_HISTORY_MESSAGES = 20


def main():
    """
    Главна функция за стартиране на Discord бота.
    Конфигурира Discord Intents и стартира клиента.
    """

    # Настройваме Discord Intents (разрешения), които ботът ще използва.
    # 'default()' включва основните.
    intents = discord.Intents.default()
    # 'message_content' е задължително за достъп до съдържанието на съобщенията.
    intents.message_content = True
    # 'members' е нужно за търсене на потребители по име/прякор в сървъра.
    intents.members = True

    # Създаваме инстанция на AsariyBot с дефинираните Intents.
    bot = AsariyBot(intents=intents)

    try:
        from webserver import keep_alive
        keep_alive()
        bot.run(DISCORD_TOKEN)
    except KeyboardInterrupt:
        # Обработваме прекъсване от клавиатура (Ctrl+C).
        logging.info("\nБотът се изключва по заявка...")
    except Exception as e:
        # Улавяме всякакви други грешки при стартиране на бота.
        logging.error(f"Грешка при стартиране на бота: {e}")
        traceback.print_exc()  # Принтираме traceback за подробности.


if __name__ == "__main__":
    # Уверяваме се, че main() функцията се извиква само когато скриптът се изпълнява директно.
    main()
