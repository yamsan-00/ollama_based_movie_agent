import os
import time
import random
import logging
import requests
from datetime import datetime, timedelta, date
from typing import Dict, List, Optional
from configs import CACHE_EXPIRY_SECONDS, MAX_INPUT_ATTEMPTS, VERBOSE_LOGGING
from utils import timeit

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('../movie_system.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class MovieScraper:
    """Handles scraping movie data from TMDB API with caching"""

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
        self.cache = {}
        self.cache_expiry = {}

    def _make_request(self, url: str, max_retries: int = 3) -> Optional[requests.Response]:
        # Check cache first
        if url in self.cache and time.time() < self.cache_expiry.get(url, 0):
            return self.cache[url]

        for attempt in range(max_retries):
            try:
                time.sleep(random.uniform(*self.delay_range))
                response = self.session.get(url, timeout=30)
                response.raise_for_status()

                # Cache successful responses
                self.cache[url] = response
                self.cache_expiry[url] = time.time() + CACHE_EXPIRY_SECONDS
                return response
            except requests.exceptions.RequestException as e:
                logger.warning(f"Request failed (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    time.sleep(random.uniform(3, 6))
                else:
                    logger.error(f"All retry attempts failed for URL: {url}")
        return None

    @timeit
    def get_movie_details(self, movie_id: str) -> Optional[Dict]:
        try:
            url = f"https://api.themoviedb.org/3/movie/{movie_id}?language=en-US"
            response = self._make_request(url)
            if not response or response.status_code != 200:
                return None

            data = response.json()
            result = {
                'source': 'TMDB',
                'tmdb_id': str(movie_id), # Ensure tmdb_id is explicitly set
                'title': data.get('title', 'N/A'),
                'original_title': data.get('original_title', 'N/A'),
                'original_language': data.get('original_language', 'N/A'),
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

            # Get credits
            credits_url = f"https://api.themoviedb.org/3/movie/{movie_id}/credits?language=en-US"
            credits_response = self._make_request(credits_url)
            if credits_response and credits_response.status_code == 200:
                credits = credits_response.json()
                result['cast'] = ', '.join([p['name'] for p in credits.get('cast', [])[:5]])
                result['directors'] = ', '.join(
                    [p['name'] for p in credits.get('crew', []) if p['job'] == 'Director'][:3]
                )

            # Get streaming providers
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

    @timeit
    def get_similar_movies(self, movie_id: str, count: int = 5, original_language: str = None) -> List[Dict]:
        try:
            url = f"https://api.themoviedb.org/3/movie/{movie_id}/similar?language=en-US"
            if original_language:
                url += f"&with_original_language={original_language}"

            response = self._make_request(url)
            if not response or response.status_code != 200:
                return []

            similar_movies = []
            for movie in response.json().get('results', [])[:count]:
                movie_data = self.get_movie_details(str(movie['id']))
                if movie_data:
                    movie_data['score'] = movie.get('popularity', 0) / 100  # Normalize score
                    similar_movies.append(movie_data)
                time.sleep(random.uniform(*self.delay_range))

            return similar_movies

        except Exception as e:
            logger.error(f"Error getting similar movies: {e}")
            return []

    @timeit
    def search_movies_basic(self, query: str, limit: int = 5) -> List[Dict]:
        try:
            search_url = (
                f"https://api.themoviedb.org/3/search/movie?"
                f"query={requests.utils.quote(query)}&"
                f"language=en-US&page=1&include_adult=false"
            )

            response = self._make_request(search_url)
            if not response or response.status_code != 200:
                return []

            results = response.json().get('results', [])
            results.sort(
                key=lambda x: (
                    x.get('popularity', 0),
                    x.get('release_date', '') or '1900-01-01'
                ),
                reverse=True
            )
            return results[:limit]
        except Exception as e:
            logger.error(f"Error searching for movies: {e}")
            return []

    @timeit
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

    @timeit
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

    @staticmethod
    def parse_date_safely(date_value) -> Optional[date]:
        if not date_value or date_value == 'N/A':
            return None

        try:
            if isinstance(date_value, date) and not isinstance(date_value, datetime):
                return date_value

            if isinstance(date_value, datetime):
                return date_value.date()

            if isinstance(date_value, str):
                date_formats = [
                    '%Y-%m-%d',
                    '%Y/%m/%d',
                    '%m/%d/%Y',
                    '%d/%m/%Y',
                    '%Y-%m-%d %H:%M:%S',
                    '%Y-%m-%dT%H:%M:%S'
                ]

                for date_format in date_formats:
                    try:
                        return datetime.strptime(date_value, date_format).date()
                    except ValueError:
                        continue

                logger.warning(f"Could not parse date: {date_value}")
                return None

            logger.warning(f"Unexpected date type: {type(date_value)}")
            return None

        except Exception as e:
            logger.error(f"Error parsing date {date_value}: {e}")
            return None

    @staticmethod
    def validate_movie_data(movie_data: Dict) -> bool:
        if not isinstance(movie_data, dict):
            return False

        required_fields = ['title']
        for field in required_fields:
            if field not in movie_data or not movie_data[field]:
                return False

        if 'release_date' in movie_data:
            movie_data['release_date'] = MovieScraper.parse_date_safely(movie_data['release_date'])

        return True