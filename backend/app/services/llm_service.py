
from langchain_ollama import ChatOllama


llm = ChatOllama(
    model="llama3.2",
    temperature=0.7
)


def get_ai_response(message: str) -> str:
    try:
        response = llm.invoke(message)
        return response.content

    except Exception as e:
        return f"AI service error: {str(e)}"
