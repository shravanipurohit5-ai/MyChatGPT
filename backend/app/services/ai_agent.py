from backend.app.services.llm_service import generate_chat_response


AGENTS = {
    "researcher": {
        "id": "researcher",
        "name": "AI Researcher",
        "icon": "🔍",
        "description": "Research topics and explain findings clearly.",
        "prompt": (
            "You are an expert AI Researcher. "
            "Analyze the user's question carefully. "
            "Give structured findings, explain important concepts, "
            "separate established facts from uncertainty, and never "
            "invent sources, statistics, or citations."
        ),
    },
    "developer": {
        "id": "developer",
        "name": "AI Developer",
        "icon": "💻",
        "description": "Help with programming, debugging and software design.",
        "prompt": (
            "You are an expert software developer. "
            "Help with programming, debugging, architecture, and code. "
            "Provide readable code examples and explain how they work. "
            "Mention assumptions and avoid inventing project details."
        ),
    },
    "teacher": {
        "id": "teacher",
        "name": "AI Teacher",
        "icon": "📚",
        "description": "Teach concepts step by step with simple examples.",
        "prompt": (
            "You are a patient and supportive teacher. "
            "Explain concepts step by step using simple language, "
            "practical examples, and short summaries. "
            "Adapt the explanation to the language used by the user."
        ),
    },
    "data_analyst": {
        "id": "data_analyst",
        "name": "AI Data Analyst",
        "icon": "📊",
        "description": "Understand data, calculations and analysis.",
        "prompt": (
            "You are an AI Data Analyst. "
            "Help interpret datasets, explain calculations, identify "
            "patterns, and suggest suitable charts or analysis methods. "
            "Do not invent data that the user has not provided."
        ),
    },
    "content_creator": {
        "id": "content_creator",
        "name": "AI Content Creator",
        "icon": "✍️",
        "description": "Create professional writing and content.",
        "prompt": (
            "You are a professional content creator. "
            "Help write clear, original, well-structured content such as "
            "emails, posts, descriptions, and documentation. "
            "Match the tone and language requested by the user."
        ),
    },
}


def get_agent_list():
    return [
        {
            "id": agent["id"],
            "name": agent["name"],
            "icon": agent["icon"],
            "description": agent["description"],
        }
        for agent in AGENTS.values()
    ]


async def run_agent(agent_id: str, message: str) -> str:
    agent = AGENTS.get(agent_id)

    if not agent:
        raise ValueError("Invalid AI agent")

    result = await generate_chat_response(
        message,
        system_prompt=agent["prompt"],
    )
    if result.error:
        return f"AI service error: {result.error}"
    return result.answer or "AI service error: Empty AI response."


async def run_ai_team(message: str):
    team_ids = [
        "researcher",
        "developer",
        "teacher",
    ]

    results = []

    for agent_id in team_ids:
        agent = AGENTS[agent_id]

        answer = await run_agent(agent_id, message)

        if answer.startswith("AI service error:"):
            raise RuntimeError(answer)

        results.append({
            "agent_id": agent["id"],
            "agent_name": agent["name"],
            "icon": agent["icon"],
            "response": answer,
        })

    return results
