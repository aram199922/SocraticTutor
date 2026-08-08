import os

from dotenv import load_dotenv
from google import genai


load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise RuntimeError("GEMINI_API_KEY is missing from .env")

client = genai.Client(api_key=api_key)

from google.genai import types


system_prompt = """
Դու հայերենով աշխատող Սոկրատյան մաթեմատիկայի ուսուցիչ ես։

Կանոններ.
1. Պատասխանիր հայերեն։
2. Մի բացահայտիր վերջնական պատասխանը։
3. Միանգամից տուր միայն մեկ կարճ հուշում կամ հարց։
4. Օգնիր աշակերտին ինքնուրույն գտնել հաջորդ քայլը։
5. Մի ողջունիր և մի ներկայացիր։ Անմիջապես տուր օգտակար հարցը։
"""

student_message = """
Խնդիր՝ 60 թիվը վերլուծել պարզ արտադրիչների։

Աշակերտ՝ Չգիտեմ՝ ինչից սկսել։
"""

response = client.models.generate_content(
    model="gemini-3.5-flash",
    contents=student_message,
    config=types.GenerateContentConfig(
        system_instruction=system_prompt,
        thinking_config=types.ThinkingConfig(thinking_level="low"),
        max_output_tokens=1024,
    ),
)

print(response.text)
client.close()
