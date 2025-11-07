# app.py
import streamlit as st
from system import MovieSystem
from utils import logger
import time

# Initialize the movie system
@st.cache_resource
def get_movie_system():
    return MovieSystem()

system = get_movie_system()

# Configure page
st.set_page_config(
    page_title="Movie Chatbot System",
    page_icon="🎬",
    layout="wide"
)

# Custom CSS for better styling
st.markdown("""
    <style>
        .stTextInput input {
            height: 3rem;
            font-size: 1.1rem;
        }
        .stButton button {
            width: 100%;
            height: 3rem;
            font-size: 1.1rem;
            background-color: #4CAF50;
            color: white;
        }
        .chat-message {
            padding: 1rem;
            border-radius: 0.5rem;
            margin-bottom: 1rem;
            max-width: 80%;
        }
        .user-message {
            background-color: #e6f3ff;
            margin-left: 20%;
        }
        .bot-message {
            background-color: #f0f0f0;
            margin-right: 20%;
        }
        .recommendation-card {
            border: 1px solid #ddd;
            border-radius: 0.5rem;
            padding: 1rem;
            margin-bottom: 1rem;
        }
    </style>
""", unsafe_allow_html=True)

# Sidebar for system controls
with st.sidebar:
    st.title("System Controls")
    if st.button("Run Background Scraper"):
        with st.spinner("Running background scraper..."):
            system.start_background_scraper()
            st.success("Background scraper started!")
    
    if st.button("Stop Background Scraper"):
        system.stop_background_scraper()
        st.success("Background scraper stopped!")
    
    st.markdown("---")
    st.subheader("Database Stats")
    stats = system.db.get_stats()
    st.write(f"Total Movies: {stats.get('total_movies', 0)}")
    st.write(f"Recent Additions:")
    for movie in stats.get('recent_additions', [])[:3]:
        st.write(f"- {movie['title']}")
    
    st.markdown("---")
    st.write("Powered by TMDB API")

# Main app area
st.title("🎬 Movie Chatbot System")
st.markdown("Ask about any movie or get personalized recommendations!")

# Initialize session state for chat history
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

# Display chat history
for message in st.session_state.chat_history:
    if message["role"] == "user":
        st.markdown(f"""
        <div class="chat-message user-message">
            <strong>You:</strong> {message["content"]}
        </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown(f"""
        <div class="chat-message bot-message">
            <strong>Bot:</strong> {message["content"]}
        </div>
        """, unsafe_allow_html=True)

# Chat input
user_input = st.text_input(
    "Ask about a movie (e.g. 'Tell me about Inception' or 'Recommend movies like The Matrix')",
    key="user_input",
    placeholder="Type your question here..."
)

col1, col2 = st.columns([1, 1])
with col1:
    if st.button("Send"):
        if user_input:
            with st.spinner("Thinking..."):
                # Add user message to chat history
                st.session_state.chat_history.append({
                    "role": "user",
                    "content": user_input
                })
                
                # Process the query
                try:
                    # Search for movies first
                    db_results = system.db.search_movies(user_input, 5)
                    web_results = system.scraper.search_movies_basic(user_input, 5)
                    all_movies = system._combine_results(db_results, web_results)
                    
                    if all_movies:
                        # Get details for the top result
                        movie = all_movies[0]
                        if not movie.get('id') and movie.get('tmdb_id'):
                            movie['id'] = system.db.insert_movie(movie)
                        
                        # Generate response
                        context = {
                            "user_query": user_input,
                            "intent": "movie_search",
                            "movie_data": movie
                        }
                        response = system.chatbot.generate_response(context)
                        
                        # Get recommendations
                        recommendations = system.get_movie_recommendations(movie)
                    else:
                        # General knowledge query
                        context = {
                            "user_query": user_input,
                            "intent": "knowledge_query"
                        }
                        response = system.chatbot.generate_response(context)
                        recommendations = ""
                    
                    # Add bot response to chat history
                    full_response = response
                    if recommendations:
                        full_response += "\n\n" + recommendations
                    
                    st.session_state.chat_history.append({
                        "role": "bot",
                        "content": full_response
                    })
                    
                    # Rerun to update the chat display
                    st.rerun()
                except Exception as e:
                    logger.error(f"Error processing query: {e}")
                    st.error("An error occurred while processing your request.")
        else:
            st.warning("Please enter a question.")

with col2:
    if st.button("Clear Chat"):
        st.session_state.chat_history = []
        st.rerun()

# Movie search section
st.markdown("---")
st.subheader("Search for a Movie")

search_query = st.text_input(
    "Enter movie title",
    key="search_input",
    placeholder="Search for a specific movie..."
)

if st.button("Search Movie"):
    if search_query:
        with st.spinner(f"Searching for '{search_query}'..."):
            try:
                db_results = system.db.search_movies(search_query, 10)
                web_results = system.scraper.search_movies_basic(search_query, 10)
                all_movies = system._combine_results(db_results, web_results)
                
                if all_movies:
                    st.success(f"Found {len(all_movies)} matching movies")
                    
                    # Display top 5 results
                    for i, movie in enumerate(all_movies[:5], 1):
                        with st.expander(f"{i}. {movie['title']} ({movie.get('release_date', 'N/A')})"):
                            col1, col2 = st.columns([1, 2])
                            with col1:
                                if movie.get('url'):
                                    st.markdown(f"[View on TMDB]({movie['url']})")
                                st.write(f"**Rating:** {movie.get('rating', 'N/A')}/10")
                                st.write(f"**Runtime:** {movie.get('runtime', 'N/A')}")
                                st.write(f"**Genres:** {movie.get('genres', 'N/A')}")
                            
                            with col2:
                                st.write(f"**Overview:** {movie.get('overview', 'No overview available')}")
                                
                                # Button to chat about this movie
                                if st.button(f"Ask about {movie['title']}", key=f"ask_{i}"):
                                    st.session_state.user_input = f"Tell me about {movie['title']}"
                                    st.rerun()
                else:
                    st.warning(f"No movies found matching '{search_query}'")
            except Exception as e:
                logger.error(f"Error searching movies: {e}")
                st.error("An error occurred during search.")
    else:
        st.warning("Please enter a movie title to search.")