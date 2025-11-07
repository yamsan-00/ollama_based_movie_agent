import os
import logging
from typing import Dict, List, Optional
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, AIMessage
from utils import timeit
from database import MovieDatabase

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('../movie_system.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class MovieChatbot:
    """Handles natural language interactions about movies"""

    def __init__(self):
        self.llm = ChatOllama(
            model=os.getenv('OLLAMA_MODEL', 'llama3'),
            base_url=os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434'),
            temperature=0.7
        )
        self.conversation_history = []

    def _extract_content(self, response):
        if isinstance(response, str):
            return response
        if hasattr(response, 'content'):
            return response.content
        if isinstance(response, dict) and 'content' in response:
            return response['content']
        if isinstance(response, tuple) and len(response) > 0:
            return str(response[0])
        return str(response)

    @timeit
    def analyze_intent(self, query: str) -> Dict:
        prompt = f"""
        Analyze the following user query about movies and determine the appropriate processing strategy:

        User Query: "{query}"

        Possible Strategies:
        1. movie_search - If the query is about finding specific movie information
        2. knowledge_query - If the query is general movie knowledge not requiring specific data
        3. database_query - If the query can be answered from our movie database

        Respond ONLY with JSON format:
        {{
            "intent": "movie_search|knowledge_query|database_query",
            "movie_title": "extracted title if applicable",
            "query_type": "specific type of query"
        }}
        """

        try:
            response = self.llm.invoke(prompt)
            content = self._extract_content(response)
            return self._parse_llm_response(content)
        except Exception as e:
            logger.error(f"LLM intent analysis failed: {e}")
            return {"intent": "knowledge_query"}

    def _parse_llm_response(self, response_content) -> Dict:
        try:
            if isinstance(response_content, str):
                if "movie_search" in response_content.lower():
                    return {
                        "intent": "movie_search",
                        "movie_title": response_content.split('"movie_title": "')[1].split('"')[0]
                    }
                elif "knowledge_query" in response_content.lower():
                    return {"intent": "knowledge_query"}
            return {"intent": "database_query"}
        except Exception as e:
            logger.error(f"Failed to parse LLM response: {e}")
            return {"intent": "knowledge_query"}

    @timeit
    def generate_recommendations(self, movie_data: Dict, db: MovieDatabase) -> str:
        try:
            similar_movies = db.get_movie_recommendations(movie_data['id'], limit=3)

            prompt = f"""
            You are a movie recommendation expert analyzing why these movies are good recommendations.
            For each recommended movie, provide:
            1. A clear explanation of why fans of the original movie would enjoy it
            2. Specific elements that connect it to the original movie
            3. Focus on storytelling, themes, and emotional experience rather than technical similarities

            Original Movie: {movie_data['title']}
            Original Language: {movie_data.get('original_language', 'N/A')}
            Genres: {movie_data.get('genres', 'N/A')}
            Summary: {movie_data.get('overview', 'No summary available')}

            Movies to Recommend:
            {[f"{m['title']} ({m.get('original_language', 'N/A')}): {m.get('overview', 'No summary')}"
              for m in similar_movies]}

            Format your response exactly like this:

            === Recommended Movies for fans of {movie_data['title']} ===

            1. {similar_movies[0]['title']} ({similar_movies[0].get('original_language', 'N/A')})
            - Why You'll Like It: [engaging explanation of appeal to original movie's fans]
            - Highlights: [2-3 specific aspects that connect to the original]

            2. {similar_movies[1]['title']} ({similar_movies[1].get('original_language', 'N/A')})
            - Why You'll Like It: [engaging explanation of appeal to original movie's fans]
            - Highlights: [2-3 specific aspects that connect to the original]

            3. {similar_movies[2]['title']} ({similar_movies[2].get('original_language', 'N/A')})
            - Why You'll Like It: [engaging explanation of appeal to original movie's fans]
            - Highlights: [2-3 specific aspects that connect to the original]

            Final Thought: [Brief summary of what makes these great recommendations]
            """

            response = self.llm.invoke(prompt)
            return self._extract_content(response)

        except Exception as e:
            logger.error(f"Recommendation generation failed: {e}")
            return "I couldn't generate recommendations at this time."

    @timeit
    def generate_response(self, context: Dict) -> str:
        try:
            prompt = self._build_prompt(context)
            response = self.llm.invoke(prompt)
            response_content = self._extract_content(response)
            self._update_conversation_history(context['user_query'], response_content)
            return response_content
        except Exception as e:
            logger.error(f"LLM response generation failed: {e}")
            return "I'm sorry, I encountered an error processing your request."

    def _build_prompt(self, context: Dict) -> str:
        if context['intent'] == "movie_search" and 'movie_data' in context:
            return f"""
            You are a helpful movie expert assistant. Provide a detailed response about the requested movie.

            Movie: {context['movie_data']['title']}
            Original Title: {context['movie_data'].get('original_title', 'N/A')}
            Language: {context['movie_data'].get('original_language', 'N/A')}
            Details: {context['movie_data']}

            User Question: "{context['user_query']}"

            Respond in a friendly, conversational tone with all relevant information.
            """
        elif context['intent'] == "knowledge_query":
            return f"""
            You are a movie expert. Answer the following general movie question.

            Question: "{context['user_query']}"

            Provide a detailed, knowledgeable response.
            """
        else:
            return f"""
            You are a movie database assistant. Answer the question based on the provided data.

            Data: {context.get('db_results', 'No specific data found')}

            Question: "{context['user_query']}"

            Respond helpfully with the available information.
            """

    def _update_conversation_history(self, user_query: str, response: str):
        self.conversation_history.extend([
            HumanMessage(content=user_query),
            AIMessage(content=response)
        ])
        if len(self.conversation_history) > 10:
            self.conversation_history = self.conversation_history[-10:]