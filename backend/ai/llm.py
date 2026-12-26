"""Shared LLM helper (Groq). Every AI feature uses this one file.

If there is no key, or the LLM call fails, it returns None,
so each feature can fall back to a simple template. The app never breaks.
"""
import os

from dotenv import load_dotenv

load_dotenv()                                   # reads GROQ_API_KEY from the .env file

GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")


def ask_llm(system_prompt: str, user_prompt: str) -> str | None:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None
    try:
        from langchain_groq import ChatGroq

        llm = ChatGroq(model=GROQ_MODEL, api_key=api_key, temperature=0.2)
        reply = llm.invoke([("system", system_prompt), ("human", user_prompt)])
        return reply.content.strip()
    except Exception as e:                      # wrong key, model retired, no internet...
        print(f"[LLM error] {type(e).__name__}: {e}")
        return None