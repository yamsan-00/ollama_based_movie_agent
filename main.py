import os
import re
import time
import random
import logging
import threading
import schedule
import requests
import mysql.connector
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from contextlib import contextmanager
from dotenv import load_dotenv
from mysql.connector import Error
from concurrent.futures import ThreadPoolExecutor
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, AIMessage

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('movie_system.log'),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)


class MovieSystemError(Exception): pass


class APIError(MovieSystemError): pass


class DatabaseError(MovieSystemError): pass


class ScrapingError(MovieSystemError): pass


class LLMError(MovieSystemError): pass


class MovieScraper:
    def __init__(self, delay_range: tuple = (1, 3)):
        self.delay_range = delay_range
        self.api_key = os.getenv('TMDB_API_KEY')
        if not self.api_key:
            raise ValueError("TMDB_API_KEY not found in environment variables")

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'application/json',
            'Authorization': f'Bearer {self.api_key}'
        })

    def _make_request(self, url: str, max_retries: int = 3) -> Optional[requests.Response]:
        for attempt in range(max_retries):
            try:
                time.sleep(random.uniform(*self.delay_range))
                response = self.session.get(url, timeout=30)
                response.raise_for_status()
                return response
            except requests.exceptions.RequestException as e:
                logger.warning(f"Request failed (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    time.sleep(random.uniform(3, 6))
                else:
                    logger.error(f"All retry attempts failed for URL: {url}")
        return None

    def get_movie_details(self, movie_id: str) -> Optional[Dict]:
        try:
            url = f"https://api.themoviedb.org/3/movie/{movie_id}?language=en-US"
            response = self._make_request(url)
            if not response or response.status_code != 200:
                return None

            data = response.json()
            result = {
                'source': 'TMDB',
                'title': data.get('title', 'N/A'),
                'rating': str(data.get('vote_average', 'N/A')),
                'runtime': f"{data.get('runtime', 0)} min" if data.get('runtime') else 'N/A',
                'release_date': data.get('release_date', 'N/A'),
                'genres': ', '.join([g['name'] for g in data.get('genres', [])[:3]]),
                'overview': data.get('overview', 'N/A'),
                'cast': 'N/A',
                'directors': 'N/A',
                'streaming_platforms': [],
                'url': f"https://www.themoviedb.org/movie/{movie_id}",
                'scraped_at': datetime.now().isoformat(),
                'status': 'upcoming' if data.get('status') == 'Rumored' else 'released'
            }

            credits_url = f"https://api.themoviedb.org/3/movie/{movie_id}/credits?language=en-US"
            credits_response = self._make_request(credits_url)
            if credits_response and credits_response.status_code == 200:
                credits = credits_response.json()
                result['cast'] = ', '.join([p['name'] for p in credits.get('cast', [])[:5]])
                result['directors'] = ', '.join(
                    [p['name'] for p in credits.get('crew', []) if p['job'] == 'Director'][:3]
                )

            providers_url = f"https://api.themoviedb.org/3/movie/{movie_id}/watch/providers"
            providers_response = self._make_request(providers_url)
            if providers_response and providers_response.status_code == 200:
                providers_data = providers_response.json().get('results', {})
                us_providers = providers_data.get('US', {})
                if us_providers:
                    result['streaming_platforms'] = [
                        p['provider_name'] for p in us_providers.get('flatrate', [])
                    ]

            return result

        except Exception as e:
            logger.error(f"Error getting movie details: {e}")
            return None

    def get_similar_movies(self, movie_id: str, count: int = 5) -> List[Dict]:
        try:
            url = f"https://api.themoviedb.org/3/movie/{movie_id}/similar?language=en-US"
            response = self._make_request(url)
            if not response or response.status_code != 200:
                return []

            similar_movies = []
            for movie in response.json().get('results', [])[:count]:
                movie_data = self.get_movie_details(str(movie['id']))
                if movie_data:
                    similar_movies.append(movie_data)
                time.sleep(random.uniform(*self.delay_range))

            return similar_movies

        except Exception as e:
            logger.error(f"Error getting similar movies: {e}")
            return []

    def get_recommendations(self, movie_id: str, count: int = 5) -> List[Dict]:
        try:
            url = f"https://api.themoviedb.org/3/movie/{movie_id}/recommendations?language=en-US"
            response = self._make_request(url)
            if not response or response.status_code != 200:
                return []

            recommended_movies = []
            for movie in response.json().get('results', [])[:count]:
                movie_data = self.get_movie_details(str(movie['id']))
                if movie_data:
                    recommended_movies.append(movie_data)
                time.sleep(random.uniform(*self.delay_range))

            return recommended_movies

        except Exception as e:
            logger.error(f"Error getting recommended movies: {e}")
            return []

    def scrape_new_movies(self, days: int = 7) -> List[Dict]:
        try:
            movies_data = []
            today = datetime.now().date()
            start_date = (today - timedelta(days=days)).strftime('%Y-%m-%d')
            end_date = (today + timedelta(days=30)).strftime('%Y-%m-%d')

            url = (
                f"https://api.themoviedb.org/3/discover/movie?"
                f"primary_release_date.gte={start_date}&"
                f"primary_release_date.lte={today}&"
                f"sort_by=popularity.desc"
            )

            upcoming_url = (
                f"https://api.themoviedb.org/3/discover/movie?"
                f"primary_release_date.gte={today}&"
                f"primary_release_date.lte={end_date}&"
                f"sort_by=popularity.desc"
            )

            for target_url in [url, upcoming_url]:
                response = self._make_request(target_url)
                if response and response.status_code == 200:
                    movies = response.json().get('results', [])
                    for movie in movies[:10]:
                        movie_data = self.get_movie_details(str(movie['id']))
                        if movie_data:
                            movies_data.append(movie_data)
                        time.sleep(random.uniform(*self.delay_range))

            return movies_data

        except Exception as e:
            logger.error(f"Error scraping new movies: {e}")
            return []

    def scrape_popular_movies(self, num_movies: int = 20) -> List[Dict]:
        try:
            movies_data = []
            url = "https://api.themoviedb.org/3/movie/popular?language=en-US"
            response = self._make_request(url)

            if response and response.status_code == 200:
                movies = response.json().get('results', [])
                for movie in movies[:num_movies]:
                    movie_data = self.get_movie_details(str(movie['id']))
                    if movie_data:
                        movies_data.append(movie_data)
                    time.sleep(random.uniform(*self.delay_range))

            return movies_data

        except Exception as e:
            logger.error(f"Error scraping popular movies: {e}")
            return []

    def search_movie(self, query: str) -> Optional[Dict]:
        try:
            search_url = (
                f"https://api.themoviedb.org/3/search/movie?"
                f"query={requests.utils.quote(query)}&"
                f"language=en-US&page=1&include_adult=false"
            )

            response = self._make_request(search_url)
            if not response or response.status_code != 200:
                return None

            results = response.json().get('results', [])
            if not results:
                return None

            # Prioritize newer and more popular movies
            filtered_results = [
                movie for movie in results
                if movie.get('release_date') and movie['release_date'] > '2010-01-01'
            ]

            # Use filtered results if available, otherwise fallback to all results
            target_results = filtered_results if filtered_results else results

            # Sort by popularity (higher is better) and release date (newer is better)
            target_results.sort(
                key=lambda x: (x.get('popularity', 0)
                               )
            )
            movie_id = target_results[0]['id']
            return self.get_movie_details(str(movie_id))

        except Exception as e:
            logger.error(f"Error searching for movie: {e}")
            return None


class MovieDatabase:
    def __init__(self):
        self.host = os.getenv('MYSQL_HOST', 'localhost')
        self.database = os.getenv('MYSQL_DATABASE', 'media_db')
        self.user = os.getenv('MYSQL_USER', 'root')
        self.password = os.getenv('MYSQL_PASSWORD', '')
        self.port = int(os.getenv('MYSQL_PORT', 3306))
        self.ensure_database()

    @contextmanager
    def get_connection(self):
        conn = None
        try:
            conn = mysql.connector.connect(
                host=self.host,
                database=self.database,
                user=self.user,
                password=self.password,
                port=self.port,
                charset='utf8mb4',
                autocommit=True
            )
            yield conn
        except Error as e:
            logger.error(f"Database error: {e}")
            raise DatabaseError(f"Database connection failed: {e}")
        finally:
            if conn and conn.is_connected():
                conn.close()

    def ensure_database(self):
        try:
            temp_config = {
                'host': self.host,
                'user': self.user,
                'password': self.password,
                'port': self.port,
                'charset': 'utf8mb4',
                'auth_plugin': 'mysql_native_password'
            }

            temp_conn = mysql.connector.connect(**temp_config)
            cursor = temp_conn.cursor()
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS {self.database} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            logger.info(f"Database '{self.database}' ensured")
            cursor.close()
            temp_conn.close()

            with self.get_connection() as conn:
                cursor = conn.cursor()

                cursor.execute("""
                               CREATE TABLE IF NOT EXISTS movies
                               (
                                   id
                                   INT
                                   AUTO_INCREMENT
                                   PRIMARY
                                   KEY,
                                   tmdb_id
                                   VARCHAR
                               (
                                   50
                               ) UNIQUE,
                                   title VARCHAR
                               (
                                   500
                               ) NOT NULL,
                                   rating DECIMAL
                               (
                                   3,
                                   1
                               ),
                                   runtime INT,
                                   release_date DATE,
                                   genres TEXT,
                                   overview TEXT,
                                   cast_members TEXT,
                                   directors TEXT,
                                   source VARCHAR
                               (
                                   100
                               ),
                                   url TEXT,
                                   status VARCHAR
                               (
                                   50
                               ) DEFAULT 'active',
                                   created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                                   updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                                   INDEX idx_tmdb_id
                               (
                                   tmdb_id
                               ),
                                   INDEX idx_title
                               (
                                   title
                               (
                                   100
                               )),
                                   INDEX idx_rating
                               (
                                   rating
                               ),
                                   INDEX idx_release_date
                               (
                                   release_date
                               ),
                                   INDEX idx_status
                               (
                                   status
                               )
                                   ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE =utf8mb4_unicode_ci
                               """)

                cursor.execute("""
                               CREATE TABLE IF NOT EXISTS streaming_platforms
                               (
                                   id
                                   INT
                                   AUTO_INCREMENT
                                   PRIMARY
                                   KEY,
                                   movie_id
                                   INT,
                                   platform_name
                                   VARCHAR
                               (
                                   100
                               ),
                                   FOREIGN KEY
                               (
                                   movie_id
                               ) REFERENCES movies
                               (
                                   id
                               ) ON DELETE CASCADE,
                                   UNIQUE KEY unique_movie_platform
                               (
                                   movie_id,
                                   platform_name
                               ),
                                   INDEX idx_platform_name
                               (
                                   platform_name
                               )
                                   ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE =utf8mb4_unicode_ci
                               """)

                cursor.execute("""
                               CREATE TABLE IF NOT EXISTS similar_movies
                               (
                                   id
                                   INT
                                   AUTO_INCREMENT
                                   PRIMARY
                                   KEY,
                                   movie_id
                                   INT,
                                   similar_movie_id
                                   INT,
                                   similarity_score
                                   DECIMAL
                               (
                                   3,
                                   2
                               ) DEFAULT 0.8,
                                   FOREIGN KEY
                               (
                                   movie_id
                               ) REFERENCES movies
                               (
                                   id
                               ) ON DELETE CASCADE,
                                   FOREIGN KEY
                               (
                                   similar_movie_id
                               ) REFERENCES movies
                               (
                                   id
                               )
                                 ON DELETE CASCADE,
                                   UNIQUE KEY unique_movie_similar
                               (
                                   movie_id,
                                   similar_movie_id
                               ),
                                   INDEX idx_similarity_score
                               (
                                   similarity_score
                               )
                                   ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE =utf8mb4_unicode_ci
                               """)

                cursor.execute("""
                               CREATE TABLE IF NOT EXISTS scraping_history
                               (
                                   id
                                   INT
                                   AUTO_INCREMENT
                                   PRIMARY
                                   KEY,
                                   scrape_date
                                   TIMESTAMP
                                   DEFAULT
                                   CURRENT_TIMESTAMP,
                                   movies_scraped
                                   INT,
                                   source
                                   VARCHAR
                               (
                                   100
                               ),
                                   status VARCHAR
                               (
                                   50
                               ),
                                   type VARCHAR
                               (
                                   100
                               ) DEFAULT 'manual',
                                   INDEX idx_scrape_date
                               (
                                   scrape_date
                               ),
                                   INDEX idx_source
                               (
                                   source
                               ),
                                   INDEX idx_status
                               (
                                   status
                               ),
                                   INDEX idx_type
                               (
                                   type
                               )
                                   ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE =utf8mb4_unicode_ci
                               """)

                cursor.execute("""
                               SELECT COUNT(*)
                               FROM information_schema.columns
                               WHERE table_name = 'movies'
                                 AND column_name = 'overview'
                               """)

                if cursor.fetchone()[0] == 0:
                    cursor.execute("""
                                   ALTER TABLE movies
                                       ADD COLUMN overview TEXT AFTER genres
                                   """)
                    logger.info("Added overview column to movies table")

                conn.commit()
                logger.info(f"Tables created/updated in database '{self.database}'")

        except Error as e:
            logger.error(f"Error creating database: {e}")
            raise DatabaseError(f"Database setup failed: {e}")

    def movie_exists(self, tmdb_id: str) -> bool:
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM movies WHERE tmdb_id = %s', (tmdb_id,))
                return cursor.fetchone()[0] > 0
        except Error as e:
            logger.error(f"Error checking movie existence: {e}")
            return False

    def insert_movie(self, movie_data: Dict) -> int:
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()

                tmdb_id = None
                if movie_data.get('url') and 'themoviedb.org/movie/' in movie_data['url']:
                    tmdb_id = movie_data['url'].split('/')[-1]

                rating = None
                if movie_data.get('rating') and movie_data['rating'] != 'N/A':
                    try:
                        rating = float(movie_data['rating'])
                    except (ValueError, TypeError):
                        rating = None

                runtime = None
                if movie_data.get('runtime') and movie_data['runtime'] != 'N/A':
                    runtime_match = re.search(r'(\d+)', movie_data['runtime'])
                    if runtime_match:
                        runtime = int(runtime_match.group(1))

                release_date = None
                if movie_data.get('release_date') and movie_data['release_date'] != 'N/A':
                    try:
                        release_date = datetime.strptime(movie_data['release_date'], '%Y-%m-%d').date()
                    except ValueError:
                        release_date = None

                insert_query = """
                               INSERT INTO movies
                               (tmdb_id, title, rating, runtime, release_date, genres, overview,
                                cast_members, directors, source, url, status)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON DUPLICATE KEY
                               UPDATE
                                   title =
                               VALUES (title), rating =
                               VALUES (rating), runtime =
                               VALUES (runtime), release_date =
                               VALUES (release_date), genres =
                               VALUES (genres), overview =
                               VALUES (overview), cast_members =
                               VALUES (cast_members), directors =
                               VALUES (directors), source =
                               VALUES (source), url =
                               VALUES (url), status =
                               VALUES (status), updated_at = CURRENT_TIMESTAMP \
                               """

                cursor.execute(insert_query, (
                    tmdb_id,
                    movie_data.get('title', 'N/A'),
                    rating,
                    runtime,
                    release_date,
                    movie_data.get('genres', 'N/A'),
                    movie_data.get('overview', 'N/A'),
                    movie_data.get('cast', 'N/A'),
                    movie_data.get('directors', 'N/A'),
                    movie_data.get('source', 'Unknown'),
                    movie_data.get('url', 'N/A'),
                    movie_data.get('status', 'active')
                ))

                movie_id = cursor.lastrowid
                if movie_id == 0:
                    cursor.execute('SELECT id FROM movies WHERE tmdb_id = %s', (tmdb_id,))
                    result = cursor.fetchone()
                    movie_id = result[0] if result else None

                if movie_id and 'streaming_platforms' in movie_data and movie_data['streaming_platforms']:
                    cursor.execute('DELETE FROM streaming_platforms WHERE movie_id = %s', (movie_id,))
                    platforms = movie_data['streaming_platforms']
                    if isinstance(platforms, str):
                        platforms = [p.strip() for p in platforms.split(',') if p.strip()]

                    if platforms:
                        platform_data = [(movie_id, platform) for platform in platforms]
                        cursor.executemany("""
                                           INSERT
                                           IGNORE INTO streaming_platforms (movie_id, platform_name)
                            VALUES (
                                           %s,
                                           %s
                                           )
                                           """, platform_data)

                conn.commit()
                return movie_id

        except Error as e:
            logger.error(f"Error inserting movie: {e}")
            raise DatabaseError(f"Movie insertion failed: {e}")

    def get_similar_movies(self, movie_id: int, limit: int = 5) -> List[Dict]:
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("""
                               SELECT m.*, GROUP_CONCAT(sp.platform_name SEPARATOR ', ') as streaming_platforms
                               FROM movies m
                                        JOIN similar_movies sm ON m.id = sm.similar_movie_id
                                        LEFT JOIN streaming_platforms sp ON m.id = sp.movie_id
                               WHERE sm.movie_id = %s
                               GROUP BY m.id
                               ORDER BY sm.similarity_score DESC
                                   LIMIT %s
                               """, (movie_id, limit))
                return cursor.fetchall()
        except Error as e:
            logger.error(f"Error getting similar movies: {e}")
            return []

    def store_similar_movies(self, movie_id: int, similar_movies: List[Dict]):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM similar_movies WHERE movie_id = %s", (movie_id,))

                for similar in similar_movies:
                    similar_db_id = self.insert_movie(similar)
                    if similar_db_id:
                        cursor.execute("""
                                       INSERT INTO similar_movies (movie_id, similar_movie_id, similarity_score)
                                       VALUES (%s, %s, %s) ON DUPLICATE KEY
                                       UPDATE similarity_score =
                                       VALUES (similarity_score)
                                       """, (movie_id, similar_db_id, similar.get('score', 0.8)))

                conn.commit()
        except Error as e:
            logger.error(f"Error storing similar movies: {e}")

    def search_movies(self, query: str, limit: int = 5) -> List[Dict]:
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                search_term = f"%{query}%"
                start_term = f"{query}%"  # For better matching of titles starting with the query

                # Enhanced search with relevance scoring
                search_query = """
                               SELECT m.*,
                                      GROUP_CONCAT(sp.platform_name SEPARATOR ', ') as streaming_platforms,
                                      CASE
                                          WHEN m.title LIKE %s THEN 100 -- Exact start match
                                          WHEN m.title LIKE %s THEN 80 -- Partial match
                                          WHEN m.cast_members LIKE %s THEN 60
                                          WHEN m.genres LIKE %s THEN 40
                                          ELSE 20
                                          END                                       AS relevance
                               FROM movies m
                                        LEFT JOIN streaming_platforms sp ON m.id = sp.movie_id
                               WHERE m.title LIKE %s
                                  OR m.genres LIKE %s
                                  OR m.cast_members LIKE %s
                                  OR m.directors LIKE %s
                               GROUP BY m.id
                               ORDER BY relevance DESC, m.rating DESC
                                   LIMIT %s \
                               """

                cursor.execute(
                    search_query,
                    (
                        start_term, search_term, search_term, search_term,  # For relevance scoring
                        search_term, search_term, search_term, search_term,  # For WHERE clause
                        limit
                    )
                )
                return cursor.fetchall()

        except Error as e:
            logger.error(f"Error searching movies: {e}")
            return []

    def log_scraping_session(self, scrape_type: str, movies_scraped: int, source: str, status: str = 'success'):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                               INSERT INTO scraping_history (type, movies_scraped, source, status)
                               VALUES (%s, %s, %s, %s)
                               """, (scrape_type, movies_scraped, source, status))
                conn.commit()
        except Error as e:
            logger.error(f"Error logging scraping session: {e}")

    def get_stats(self) -> Dict:
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                stats = {}

                cursor.execute('SELECT COUNT(*) as count FROM movies')
                stats['total_movies'] = cursor.fetchone()['count']

                cursor.execute("""
                               SELECT status, COUNT(*) as count
                               FROM movies
                               GROUP BY status
                               """)
                stats['by_status'] = {row['status']: row['count'] for row in cursor.fetchall()}

                cursor.execute("""
                               SELECT title, created_at
                               FROM movies
                               ORDER BY created_at DESC LIMIT 5
                               """)
                stats['recent_additions'] = cursor.fetchall()

                cursor.execute("""
                               SELECT source, COUNT(*) as count
                               FROM movies
                               GROUP BY source
                               """)
                stats['by_source'] = {row['source']: row['count'] for row in cursor.fetchall()}

                cursor.execute("""
                               SELECT genres, COUNT(*) as count
                               FROM movies
                               WHERE genres IS NOT NULL AND genres != 'N/A'
                               GROUP BY genres
                               ORDER BY count DESC
                                   LIMIT 5
                               """)
                stats['top_genres'] = cursor.fetchall()

                return stats

        except Error as e:
            logger.error(f"Error getting statistics: {e}")
            return {}


class MovieChatbot:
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
                    return {"intent": "movie_search",
                            "movie_title": response_content.split('"movie_title": "')[1].split('"')[0]}
                elif "knowledge_query" in response_content.lower():
                    return {"intent": "knowledge_query"}
            return {"intent": "database_query"}
        except Exception as e:
            logger.error(f"Failed to parse LLM response: {e}")
            return {"intent": "knowledge_query"}

    def generate_recommendations(self, movie_data: Dict, db: MovieDatabase) -> str:
        try:
            similar_movies = db.get_similar_movies(movie_data['id'], limit=3)

            prompt = f"""
            You are a movie recommendation expert. Given the following movie details,
            suggest similar movies that fans would enjoy. For each recommendation,
            mention 1-2 key similarities (genre, theme, style, etc.).

            Movie: {movie_data['title']}
            Genres: {movie_data.get('genres', 'N/A')}
            Themes: {', '.join(self._extract_themes(movie_data)) if self._extract_themes(movie_data) else 'N/A'}

            Available similar movies:
            {[m['title'] for m in similar_movies] if similar_movies else 'None found'}

            Format your response as follows:
            - Similarity 1: Movie 1 (Year) - Key similarity
            - Similarity 2: Movie 2 (Year) - Key similarity
            - Similarity 3: Movie 3 (Year) - Key similarity

            Also include a brief explanation of why these recommendations were chosen.
            """

            response = self.llm.invoke(prompt)
            return self._extract_content(response)
        except Exception as e:
            logger.error(f"Recommendation generation failed: {e}")
            return "I couldn't generate recommendations at this time."

    def _extract_themes(self, movie_data: Dict) -> List[str]:
        try:
            prompt = f"""
            Extract 3-5 key themes from this movie description:
            Title: {movie_data['title']}
            Genres: {movie_data.get('genres', 'N/A')}
            Summary: {movie_data.get('overview', 'No summary available')}

            Return ONLY a comma-separated list of themes.
            """

            response = self.llm.invoke(prompt)
            themes = self._extract_content(response).split(',')
            return [t.strip() for t in themes if t.strip()]
        except Exception as e:
            logger.error(f"Theme extraction failed: {e}")
            return []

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


class MovieSystem:
    def __init__(self):
        self.scraper = MovieScraper()
        self.db = MovieDatabase()
        self.chatbot = MovieChatbot()
        self.executor = ThreadPoolExecutor(max_workers=4)
        self.running = False

    def display_menu(self):
        print("\nMovie System Menu:")
        print("1. Search Movie")
        print("2. Exit")
        return input("Enter your choice (1-2): ").strip()

    def search_movie_flow(self):
        while True:
            movie_name = input("\nEnter movie name (or 'b' to go back): ").strip()
            if movie_name.lower() == 'b':
                return

            if not movie_name:
                print("Please enter a valid movie name.")
                continue

            db_results = self.db.search_movies(movie_name, limit=5)

            if db_results:
                print("\nFound matching movies:")
                for i, movie in enumerate(db_results, 1):
                    release_date = movie.get('release_date')
                    if release_date and release_date != 'N/A':
                        if isinstance(release_date, str):
                            release_year = release_date.split('-')[0]
                        else:  # It's a datetime.date object
                            release_year = str(release_date.year)
                    else:
                        release_year = 'Unknown'

                    print(f"{i}. {movie['title']} ({release_year})")

                while True:
                    selection = input("\nSelect a movie (1-5) or 'b' to go back: ").strip().lower()
                    if selection == 'b':
                        break
                    try:
                        selected_idx = int(selection) - 1
                        if 0 <= selected_idx < len(db_results):
                            selected_movie = db_results[selected_idx]
                            self.display_movie_info(selected_movie)
                            return
                        else:
                            print(f"Invalid selection. Please choose between 1 and {len(db_results)}.")
                    except ValueError:
                        print("Invalid input. Please enter a number or 'b' to go back.")
            else:
                print("Movie not found in database. Searching online...")
                movie = self.scraper.search_movie(movie_name)
                if movie:
                    movie_id = self.db.insert_movie(movie)
                    if movie_id:
                        db_results = self.db.search_movies(movie_name, limit=1)
                        if db_results:
                            print(f"\n Found '{movie['title']}' online and added to database!")
                            self.display_movie_info(db_results[0])
                            return
                        else:
                            print(" Error: Movie added but not found in database.")
                    else:
                        print(" Failed to add movie to database.")
                else:
                    suggestions = self._get_search_suggestions(movie_name)
                    if suggestions:
                        print("\n Movie not found. Did you mean:")
                        for i, suggestion in enumerate(suggestions, 1):
                            print(f"{i}. {suggestion}")

                        suggestion_choice = input("\nSelect a suggestion (1-3) or 'r' to retry: ").strip().lower()
                        if suggestion_choice.isdigit():
                            choice_idx = int(suggestion_choice) - 1
                            if 0 <= choice_idx < len(suggestions):
                                movie_name = suggestions[choice_idx]
                                continue  #
                    else:
                        print("\n Movie not found online. Please check spelling or try a different title.")

    def _get_search_suggestions(self, query: str) -> List[str]:
        """Generate search suggestions for possible typos"""
        try:
            suggestions = []

            if len(query) > 5 and any(query[i] == query[i + 1] for i in range(len(query) - 1)):
                simplified = re.sub(r'(.)\1+', r'\1', query)
                suggestions.append(simplified)

            if not suggestions:
                common_endings = ["movie", "film", "story", "tale", "adventure"]
                for ending in common_endings:
                    if ending not in query.lower():
                        suggestions.append(f"{query} {ending}")
                        break

            articles = ["the ", "a ", "an "]
            for article in articles:
                if query.lower().startswith(article):
                    without_article = query[len(article):].strip()
                    suggestions.append(without_article)
                    break

            return suggestions[:3]

        except Exception:
            return []

    def display_movie_info(self, movie):
        # Generate recommendations in the background while user selects format
        recommendations_future = self.executor.submit(self.get_movie_recommendations, movie['title'])

        # Ask for output format
        print("\nChoose output format:")
        print("1. Chatbot-style response")
        print("2. Structured metadata")
        print("3. Both formats")
        while True:
            choice = input("Enter your choice (1-3): ").strip()
            if choice in ['1', '2', '3']:
                break
            print("Invalid choice. Please enter 1, 2, or 3.")

        # Generate outputs based on choice
        bot_response = ""
        metadata = ""

        if choice in ['1', '3']:
            context = {
                "user_query": f"Tell me about {movie['title']}",
                "intent": "movie_search",
                "movie_data": movie
            }
            bot_response = self.chatbot.generate_response(context)

        if choice in ['2', '3']:
            metadata = self._format_metadata(movie)

        # Get recommendations result
        recommendations = recommendations_future.result()

        # Display the chosen outputs and recommendations together
        if choice == '1':
            print(f"\n{bot_response}")
            print(f"\n{recommendations}")
        elif choice == '2':
            print(f"\n{metadata}")
            print(f"\n{recommendations}")
        elif choice == '3':
            print(f"\nChatbot Response:\n{bot_response}")
            print(f"\nStructured Metadata:\n{metadata}")
            print(f"\n{recommendations}")

    def _format_metadata(self, movie):
        metadata = []
        metadata.append(f"Title: {movie['title']}")

        # FIX: Handle both string and date objects for release_date
        release_date = movie.get('release_date')
        if release_date and release_date != 'N/A':
            if isinstance(release_date, str):
                metadata.append(f"Release Date: {release_date}")
            else:  # It's a datetime.date object
                metadata.append(f"Release Date: {release_date.isoformat()}")

        if movie.get('rating') and movie['rating'] != 'N/A':
            metadata.append(f"Rating: {movie['rating']}/10")

        if movie.get('runtime') and movie['runtime'] != 'N/A':
            metadata.append(f"Runtime: {movie['runtime']}")

        if movie.get('genres') and movie['genres'] != 'N/A':
            metadata.append(f"Genres: {movie['genres']}")

        if movie.get('directors') and movie['directors'] != 'N/A':
            metadata.append(f"Directors: {movie['directors']}")

        if movie.get('cast_members') and movie['cast_members'] != 'N/A':
            metadata.append(f"Cast: {movie['cast_members']}")

        if movie.get('overview') and movie['overview'] != 'N/A':
            metadata.append(f"Overview: {movie['overview']}")

        if movie.get('streaming_platforms'):
            platforms = movie['streaming_platforms']
            if isinstance(platforms, str):
                platforms = [p.strip() for p in platforms.split(',') if p.strip()]
            if platforms:
                metadata.append(f"Available on: {', '.join(platforms)}")

        return '\n'.join(metadata)

    def get_movie_recommendations(self, movie_title: str) -> str:
        try:
            db_results = self.db.search_movies(movie_title, limit=1)
            if not db_results:
                return "No recommendations available for this movie."

            movie_data = db_results[0]
            similar_movies = self.db.get_similar_movies(movie_data['id'])

            if not similar_movies:
                if 'tmdb_id' in movie_data:
                    similar_from_api = self.scraper.get_similar_movies(movie_data['tmdb_id'])
                    if similar_from_api:
                        self.db.store_similar_movies(movie_data['id'], similar_from_api)
                        similar_movies = self.db.get_similar_movies(movie_data['id'])

            if similar_movies:
                recommendations = self.chatbot.generate_recommendations(movie_data, self.db)
                return f"Recommendations for {movie_data['title']}:\n\n{recommendations}"
            return "No similar movies found in our database."

        except Exception as e:
            logger.error(f"Recommendation failed: {e}")
            return "I encountered an error getting recommendations."

    def start_background_scraper(self, interval_hours: int = 12):
        if self.running:
            return

        self.running = True

        schedule.every(interval_hours).hours.do(self._run_background_update)
        schedule.every().day.at("03:00").do(self._run_daily_refresh)

        self.scraper_thread = threading.Thread(target=self._run_scheduler, daemon=True)
        self.scraper_thread.start()

        self.executor.submit(self._run_background_update)
        logger.info(f"Background scraper started with {interval_hours}h interval")

    def stop_background_scraper(self):
        self.running = False
        schedule.clear()
        logger.info("Background scraper stopped")

    def _run_scheduler(self):
        while self.running:
            schedule.run_pending()
            time.sleep(60)

    def _run_background_update(self):
        try:
            logger.info("Starting background movie update...")
            new_movies = self.scraper.scrape_new_movies(days=7)
            added_count = 0

            for movie in new_movies:
                if self.db.insert_movie(movie):
                    added_count += 1

            self.db.log_scraping_session(
                'background_update',
                added_count,
                'TMDB',
                'success' if added_count > 0 else 'no_new_movies'
            )
            logger.info(f"Background update complete. Added {added_count} new movies")

        except Exception as e:
            logger.error(f"Background update failed: {e}")
            self.db.log_scraping_session('background_update', 0, 'TMDB', 'failed')

    def _run_daily_refresh(self):
        try:
            logger.info("Starting daily popular movies refresh...")
            popular_movies = self.scraper.scrape_popular_movies(num_movies=50)
            added_count = 0

            for movie in popular_movies:
                if self.db.insert_movie(movie):
                    added_count += 1

            self.db.log_scraping_session(
                'daily_refresh',
                added_count,
                'TMDB',
                'success' if added_count > 0 else 'no_new_movies'
            )
            logger.info(f"Daily refresh complete. Added {added_count} popular movies")

        except Exception as e:
            logger.error(f"Daily refresh failed: {e}")
            self.db.log_scraping_session('daily_refresh', 0, 'TMDB', 'failed')


def main():
    try:
        system = MovieSystem()
        system.start_background_scraper(interval_hours=12)

        print("\nWelcome to the Movie Information System!")
        print("Type 'help' at any time for assistance.\n")

        while True:
            choice = system.display_menu()

            if choice == '1':
                system.search_movie_flow()
            elif choice == '2':
                system.stop_background_scraper()
                print("\nThank you for using the Movie Information System. Goodbye!")
                break
            elif choice.lower() == 'help':
                print("\nHelp:")
                print("1. Search Movie - Find information about any movie")
                print("2. Exit - Close the application")
            else:
                print("Invalid choice. Please try again.")

    except Exception as e:
        logger.error(f"System error: {e}")
    finally:
        if 'system' in locals():
            system.stop_background_scraper()


if __name__ == "__main__":
    main()