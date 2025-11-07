import os
import re
import json
import logging
import mysql.connector
from datetime import datetime, timedelta, date
from typing import Dict, List, Optional
from contextlib import contextmanager
from mysql.connector import Error
from utils import timeit, DatabaseError
from scraper import MovieScraper

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('../movie_system.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class MovieDatabase:
    """Handles all database operations with caching"""

    def __init__(self):
        self.host = os.getenv('MYSQL_HOST', 'localhost')
        self.database = os.getenv('MYSQL_DATABASE', 'media_db')
        self.user = os.getenv('MYSQL_USER', 'root')
        self.password = os.getenv('MYSQL_PASSWORD', '')
        self.port = int(os.getenv('MYSQL_PORT', 3306))
        self.auth_plugin = 'mysql_native_password'
        self._cache = {}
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
                autocommit=True,
                auth_plugin=self.auth_plugin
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
                'auth_plugin': self.auth_plugin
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
                                   original_title VARCHAR
                               (
                                   500
                               ),
                                   original_language VARCHAR
                               (
                                   10
                               ),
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
                               ),
                                   INDEX idx_original_language
                               (
                                   original_language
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
                                   similarity_attributes JSON,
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
                               CREATE TABLE IF NOT EXISTS movie_recommendations
                               (
                                   id
                                   INT
                                   AUTO_INCREMENT
                                   PRIMARY
                                   KEY,
                                   source_movie_id
                                   INT
                                   NOT
                                   NULL,
                                   recommended_movie_id
                                   INT
                                   NOT
                                   NULL,
                                   similarity_score
                                   DECIMAL
                               (
                                   3,
                                   2
                               ) DEFAULT 0.8,
                                   similarity_reasons JSON,
                                   created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                                   FOREIGN KEY
                               (
                                   source_movie_id
                               ) REFERENCES movies
                               (
                                   id
                               ) ON DELETE CASCADE,
                                   FOREIGN KEY
                               (
                                   recommended_movie_id
                               ) REFERENCES movies
                               (
                                   id
                               )
                                 ON DELETE CASCADE,
                                   UNIQUE KEY unique_movie_recommendation
                               (
                                   source_movie_id,
                                   recommended_movie_id
                               ),
                                   INDEX idx_source_movie
                               (
                                   source_movie_id
                               ),
                                   INDEX idx_recommended_movie
                               (
                                   recommended_movie_id
                               )
                                   ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE =utf8mb4_unicode_ci
                               """)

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

    @timeit
    def insert_movie(self, movie_data: Dict) -> int:
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()

                tmdb_id = None
                if movie_data.get('url') and 'themoviedb.org/movie/' in movie_data['url']:
                    tmdb_id = movie_data['url'].split('/')[-1]
                elif movie_data.get('tmdb_id'):  # Added to handle tmdb_id directly
                    tmdb_id = movie_data['tmdb_id']

                # Check if movie already exists by tmdb_id and return its ID
                if tmdb_id:
                    cursor.execute('SELECT id FROM movies WHERE tmdb_id = %s', (tmdb_id,))
                    result = cursor.fetchone()
                    if result:
                        return result[0]  # Movie already exists, return its ID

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

                release_date = MovieScraper.parse_date_safely(movie_data.get('release_date'))

                insert_query = """
                               INSERT INTO movies (tmdb_id, title, original_title, original_language, rating, runtime, \
                                                   release_date, genres, overview, cast_members, directors, source, url, \
                                                   status) \
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                               """

                cursor.execute(insert_query, (
                    tmdb_id,
                    movie_data.get('title', 'N/A'),
                    movie_data.get('original_title', 'N/A'),
                    movie_data.get('original_language', 'N/A'),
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

                if movie_id and 'streaming_platforms' in movie_data and movie_data['streaming_platforms']:
                    # No need to delete if it's a new insert, but good for robustness if this becomes an update path
                    # cursor.execute('DELETE FROM streaming_platforms WHERE movie_id = %s', (movie_id,))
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
            # Handle duplicate TMDB ID specifically if ON DUPLICATE KEY UPDATE is removed
            if "Duplicate entry" in str(e) and "for key 'movies.tmdb_id'" in str(e):
                logger.warning(f"Movie with tmdb_id {tmdb_id} already exists. Retrieving its ID.")
                with self.get_connection() as conn_inner:
                    cursor_inner = conn_inner.cursor()
                    cursor_inner.execute('SELECT id FROM movies WHERE tmdb_id = %s', (tmdb_id,))
                    result = cursor_inner.fetchone()
                    if result:
                        return result[0]
            logger.error(f"Error inserting movie: {e}")
            raise DatabaseError(f"Movie insertion failed: {e}")
        except Exception as e:
            logger.error(f"Unexpected error inserting movie: {e}")
            raise DatabaseError(f"Movie insertion failed: {e}")

    @timeit
    def store_movie_recommendation(self, source_movie_id: int, recommended_movie_id: int,
                                   similarity_score: float = 0.8, similarity_reasons: Dict = None):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                               INSERT INTO movie_recommendations (source_movie_id, recommended_movie_id,
                                                                  similarity_score, similarity_reasons)
                               VALUES (%s, %s, %s, %s) ON DUPLICATE KEY
                               UPDATE
                                   similarity_score =
                               VALUES (similarity_score), similarity_reasons =
                               VALUES (similarity_reasons), created_at = CURRENT_TIMESTAMP
                               """, (
                                   source_movie_id,
                                   recommended_movie_id,
                                   similarity_score,
                                   json.dumps(similarity_reasons) if similarity_reasons else None
                               ))
                conn.commit()
        except Error as e:
            logger.error(f"Error storing movie recommendation: {e}")
            raise DatabaseError(f"Movie recommendation storage failed: {e}")

    @timeit
    def get_movie_recommendations(self, movie_id: int, limit: int = 5) -> List[Dict]:
        cache_key = f"recommendations_{movie_id}_{limit}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("""
                               SELECT m.*,
                                      mr.similarity_score,
                                      mr.similarity_reasons,
                                      GROUP_CONCAT(sp.platform_name SEPARATOR ', ') as streaming_platforms
                               FROM movies m
                                        JOIN movie_recommendations mr ON m.id = mr.recommended_movie_id
                                        LEFT JOIN streaming_platforms sp ON m.id = sp.movie_id
                               WHERE mr.source_movie_id = %s
                               GROUP BY m.id
                               ORDER BY mr.similarity_score DESC
                                   LIMIT %s
                               """, (movie_id, limit))
                results = cursor.fetchall()
                self._cache[cache_key] = results
                return results
        except Error as e:
            logger.error(f"Error getting movie recommendations: {e}")
            return []

    @timeit
    def get_similar_movies(self, movie_id: int, limit: int = 5) -> List[Dict]:
        cache_key = f"similar_{movie_id}_{limit}"
        if cache_key in self._cache:
            return self._cache[cache_key]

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
                results = cursor.fetchall()
                self._cache[cache_key] = results
                return results
        except Error as e:
            logger.error(f"Error getting similar movies: {e}")
            return []

    @timeit
    def store_similar_movies(self, movie_id: int, similar_movies: List[Dict]):
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM similar_movies WHERE movie_id = %s", (movie_id,))

                for similar in similar_movies:
                    # Ensure similar movie is in DB and get its ID
                    similar_db_id = self.insert_movie(similar)
                    if similar_db_id:
                        similarity_attrs = {
                            'genres': similar.get('genres', ''),
                            'language': similar.get('original_language', ''),
                            'directors': similar.get('directors', '')
                        }
                        cursor.execute("""
                                       INSERT INTO similar_movies (movie_id, similar_movie_id, similarity_score,
                                                                   similarity_attributes)
                                       VALUES (%s, %s, %s, %s) ON DUPLICATE KEY
                                       UPDATE
                                           similarity_score =
                                       VALUES (similarity_score), similarity_attributes =
                                       VALUES (similarity_attributes)
                                       """, (movie_id, similar_db_id, similar.get('score', 0.8),
                                             json.dumps(similarity_attrs)))

                conn.commit()
                # Clear relevant cache entries
                self._cache = {k: v for k, v in self._cache.items() if not k.startswith(f"similar_{movie_id}_")}
        except Error as e:
            logger.error(f"Error storing similar movies: {e}")

    @timeit
    def search_movies(self, query: str, limit: int = 5) -> List[Dict]:
        cache_key = f"search_{query}_{limit}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        try:
            with self.get_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                search_term = f"%{query}%"
                start_term = f"{query}%"

                search_query = """
                               SELECT m.*,
                                      GROUP_CONCAT(sp.platform_name SEPARATOR ', ') as streaming_platforms,
                                      CASE
                                          WHEN m.title LIKE %s THEN 100
                                          WHEN m.title LIKE %s THEN 80
                                          WHEN m.cast_members LIKE %s THEN 60
                                          WHEN m.genres LIKE %s THEN 40
                                          ELSE 20
                                          END                                       as relevance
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
                        start_term, search_term, search_term, search_term,
                        search_term, search_term, search_term, search_term,
                        limit
                    )
                )
                results = cursor.fetchall()
                self._cache[cache_key] = results
                return results

        except Error as e:
            logger.error(f"Error searching movies: {e}")
            return []

    @timeit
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

    @timeit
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

                cursor.execute("""
                               SELECT original_language, COUNT(*) as count
                               FROM movies
                               WHERE original_language IS NOT NULL AND original_language != 'N/A'
                               GROUP BY original_language
                               ORDER BY count DESC
                                   LIMIT 5
                               """)
                stats['top_languages'] = cursor.fetchall()

                return stats

        except Error as e:
            logger.error(f"Error getting statistics: {e}")
            return {}

    @staticmethod
    def parse_date_safely(date_value) -> Optional[date]:
        return MovieScraper.parse_date_safely(date_value)

    @staticmethod
    def validate_movie_data(movie_data: Dict) -> bool:
        return MovieScraper.validate_movie_data(movie_data)