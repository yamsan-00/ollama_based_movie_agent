from concurrent.futures import ThreadPoolExecutor
import time
import threading
from datetime import datetime, timedelta, date
from typing import List, Dict
import logging
import schedule
from scraper import MovieScraper
from database import MovieDatabase
from chatbot import MovieChatbot
from config import MAX_INPUT_ATTEMPTS, VERBOSE_LOGGING, CACHE_EXPIRY_SECONDS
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


class MovieSystem:
    """Main system class with improved input handling and performance"""

    def __init__(self):
        self.scraper = MovieScraper()
        self.db = MovieDatabase()
        self.chatbot = MovieChatbot()
        self.executor = ThreadPoolExecutor(max_workers=4)
        self.running = False
        self.metrics = {
            'search_times': [],
            'api_calls': 0,
            'db_queries': 0
        }

    def record_metric(self, metric_name, value):
        if metric_name in self.metrics:
            if isinstance(self.metrics[metric_name], list):
                self.metrics[metric_name].append(value)
            else:
                self.metrics[metric_name] += value

    def get_user_input(self, prompt, options=None, allow_empty=False):
        """Improved input handling with better validation"""
        attempt = 0
        while attempt < MAX_INPUT_ATTEMPTS:
            try:
                user_input = input(prompt).strip()
                if not user_input and not allow_empty:
                    raise ValueError("Input cannot be empty")

                if options and user_input.lower() not in [o.lower() for o in options]:
                    print(f"Invalid input. Please enter one of: {', '.join(options)}")
                    attempt += 1
                    continue

                return user_input
            except EOFError:
                return ""
            except Exception as e:
                print(f"Input error: {e}")
                attempt += 1

        raise ValueError("Maximum input attempts reached")

    def display_menu(self):
        print("\nMovie System Menu:")
        print("1. Search Movie")
        print("2. Exit")
        return self.get_user_input(
            "Enter your choice (1-2): ",
            options=['1', '2', 'help'],
            allow_empty=False
        )

    def search_movie_flow(self):
        while True:
            try:
                movie_name = self.get_user_input(
                    "\nEnter movie name (or 'back' to return): ",
                    allow_empty=False
                )

                if movie_name.lower() in ['b', 'back']:
                    return

                start_time = time.time()

                with ThreadPoolExecutor() as executor:
                    db_future = executor.submit(self.db.search_movies, movie_name, 10)
                    web_future = executor.submit(self.scraper.search_movies_basic, movie_name, 10)
                    db_results = db_future.result()
                    web_results = web_future.result()

                all_movies = self._combine_results(db_results, web_results)

                if not all_movies:
                    print(f"\nNo movies found matching '{movie_name}'")
                    continue

                print(f"\nFound {len(all_movies)} matching movies:")
                for i, movie in enumerate(all_movies[:10], 1):
                    release_date = movie.get('release_date')
                    if release_date and isinstance(release_date, date):
                        release_year = release_date.year
                    elif release_date and isinstance(release_date, str):
                        release_year = release_date.split('-')[0] if '-' in release_date else release_date[:4]
                    else:
                        release_year = 'Unknown'

                    source = movie.get('source', 'Unknown')
                    if movie.get('tmdb_id'):
                        source = f"TMDB {movie['tmdb_id']}"
                    print(f"{i}. {movie['title']} ({release_year}) [{source}]")

                selection = self.get_user_input(
                    "\nSelect a movie (1-10), 'back' to return, or 'search' to try again: ",
                    options=[str(i) for i in range(1, 11)] + ['back', 'b', 'search', 's'],
                    allow_empty=False
                )

                if selection.lower() in ['b', 'back']:
                    return
                if selection.lower() in ['s', 'search']:
                    continue

                selected_idx = int(selection) - 1
                selected_movie = all_movies[selected_idx]
                self.display_movie_info(selected_movie)
                return

            except ValueError as e:
                print(f"Input error: {e}")
            except Exception as e:
                logger.error(f"Search error: {e}")
                print("An error occurred during search. Please try again.")

    def _combine_results(self, db_results: List[Dict], web_results: List[Dict]) -> List[Dict]:
        all_movies = []
        seen_ids = set()

        # Process DB results
        for movie in db_results:
            # Ensure release_date is a date object or None
            movie['release_date'] = MovieScraper.parse_date_safely(movie.get('release_date'))

            key = f"tmdb_{movie['tmdb_id']}" if movie.get(
                'tmdb_id') else f"{movie['title']}_{movie.get('release_date', '')}"
            if key not in seen_ids:
                seen_ids.add(key)
                movie['source'] = 'Database'
                all_movies.append(movie)

        # Process Web results
        for movie in web_results:
            tmdb_id = str(movie.get('id', ''))
            key = f"tmdb_{tmdb_id}" if tmdb_id else f"{movie.get('title', '')}_{movie.get('release_date', '')}"
            if key not in seen_ids:
                seen_ids.add(key)
                movie_detail = self.scraper.get_movie_details(tmdb_id)
                if movie_detail:
                    # Ensure release_date is a date object or None for web results too
                    movie_detail['release_date'] = MovieScraper.parse_date_safely(movie_detail.get('release_date'))
                    movie_detail['source'] = 'TMDB'
                    all_movies.append(movie_detail)

        # Sort the combined list
        all_movies.sort(
            key=lambda x: (
                x.get('release_date') or date.min,  # Now all release_date values are either datetime.date or None
                float(x.get('rating', 0)) if x.get('rating') and x['rating'] != 'N/A' else 0
            ),
            reverse=True
        )
        return all_movies

    def display_movie_info(self, movie):
        try:
            start_time = time.time()


            db_movie_id = None
            if movie.get('id'):
                db_movie_id = movie['id']
            elif movie.get('tmdb_id'):
                db_movie_id = self.db.insert_movie(movie)
                movie['id'] = db_movie_id

            if not db_movie_id:
                logger.error(f"Could not get a valid database ID for movie: {movie.get('title', 'Unknown')}")
                print("\nCould not process this movie for recommendations. Please try another.")
                return


            with ThreadPoolExecutor() as executor:
                recommendations_future = executor.submit(self.get_movie_recommendations_for_display, movie)

                choice = self.get_user_input(
                    "\nChoose output format:\n1. Chatbot-style\n2. Structured metadata\n3. Both\nEnter choice (1-3): ",
                    options=['1', '2', '3'],
                    allow_empty=False
                )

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

                recommendations = recommendations_future.result()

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

                self.record_metric('search_times', time.time() - start_time)
                if VERBOSE_LOGGING:
                    print(f"\nTotal response time: {time.time() - start_time:.2f} seconds")

        except Exception as e:
            logger.error(f"Error displaying movie: {e}")
            print("\nWe couldn't display that movie's information.")
            print("Possible reasons:")
            print("- The movie details may be incomplete")
            print("- Our database may be temporarily unavailable")
            print("Please try again later or try a different movie.")

    def _format_metadata(self, movie):
        metadata = []
        metadata.append(f"Title: {movie['title']}")

        if movie.get('original_title') and movie['original_title'] != 'N/A' and movie['original_title'] != movie[
            'title']:
            metadata.append(f"Original Title: {movie['original_title']}")

        if movie.get('original_language') and movie['original_language'] != 'N/A':
            metadata.append(f"Original Language: {movie['original_language']}")

        release_date = movie.get('release_date')
        if release_date and release_date != 'N/A':
            if isinstance(release_date, (date, datetime)):
                metadata.append(f"Release Date: {release_date.strftime('%Y-%m-%d')}")
            elif isinstance(release_date, str):
                try:
                    parsed_date = datetime.strptime(release_date, '%Y-%m-%d').date()
                    metadata.append(f"Release Date: {parsed_date.strftime('%Y-%m-%d')}")
                except ValueError:
                    metadata.append(f"Release Date: {release_date}")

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


    def get_movie_recommendations_for_display(self, movie_data: Dict) -> str:
        """Helper method to pass movie_data to the actual recommendation logic."""
        return self.get_movie_recommendations(movie_data)

    @timeit
    def get_movie_recommendations(self, movie_data: Dict) -> str:
        try:
            if not movie_data or not movie_data.get('id'):
                logger.error("get_movie_recommendations called without valid movie_data or ID.")
                return "No recommendations available for this movie (internal error)."

            stored_recommendations = self.db.get_movie_recommendations(movie_data['id'])
            if stored_recommendations:
                logger.info(f"Using stored recommendations for movie {movie_data['id']}")
                return self.chatbot.generate_recommendations(movie_data, self.db)


            similar_movies = self.db.get_similar_movies(movie_data['id'])

            if not similar_movies and 'tmdb_id' in movie_data:
                full_details = self.scraper.get_movie_details(movie_data['tmdb_id'])
                original_lang = full_details.get('original_language') if full_details else None

                similar_from_api = self.scraper.get_similar_movies(
                    movie_data['tmdb_id'],
                    original_language=original_lang
                )

                if similar_from_api:
                    self.db.store_similar_movies(movie_data['id'], similar_from_api)
                    similar_movies = self.db.get_similar_movies(movie_data['id'])

            if not similar_movies and 'genres' in movie_data:
                logger.info(f"No similar movies found, trying genre-based search for {movie_data['title']}")
                genre_based = self._get_genre_based_recommendations(movie_data)
                if genre_based:
                    self.db.store_similar_movies(movie_data['id'], genre_based)
                    similar_movies = self.db.get_similar_movies(movie_data['id'])

            if not similar_movies:
                popular_in_genre = self._get_popular_in_genre(movie_data)
                if popular_in_genre:
                    return self._format_fallback_recommendations(popular_in_genre)

            if similar_movies:
                for similar_movie in similar_movies:
                    if 'id' in similar_movie:
                        similarity_reasons = {
                            'genres': similar_movie.get('genres'),
                            'language': similar_movie.get('original_language'),
                            'directors': similar_movie.get('directors')
                        }
                        self.db.store_movie_recommendation(
                            movie_data['id'],
                            similar_movie['id'],
                            similar_movie.get('score', 0.8),
                            similarity_reasons
                        )

                return self.chatbot.generate_recommendations(movie_data, self.db)


            return self._get_fallback_recommendations(movie_data)

        except Exception as e:
            logger.error(f"Recommendation failed for {movie_data.get('title', 'Unknown')}: {e}")
            return "I encountered an error getting recommendations."



    def _get_genre_based_recommendations(self, movie_data: Dict) -> List[Dict]:
        try:
            if not movie_data.get('genres'):
                return []


            genres_list = [g.strip() for g in movie_data['genres'].split(',') if g.strip()]
            if not genres_list:
                return []



            primary_genre_name = genres_list[0]
            url = (
                f"https://api.themoviedb.org/3/discover/movie?"
                f"with_genres={primary_genre_name}&"  # This needs to be a genre ID, not name
                f"sort_by=popularity.desc"
            )

            if movie_data.get('original_language'):
                url += f"&with_original_language={movie_data['original_language']}"

            response = self.scraper._make_request(url)
            if not response or response.status_code != 200:
                return []

            movies = []
            for result in response.json().get('results', [])[:5]:
                movie = self.scraper.get_movie_details(str(result['id']))
                if movie:
                    movie['score'] = result.get('popularity', 0) / 100
                    movies.append(movie)

            return movies

        except Exception as e:
            logger.error(f"Genre-based recommendation failed: {e}")
            return []

    def _get_popular_in_genre(self, movie_data: Dict) -> List[Dict]:
        """Get popular movies in the same genre as fallback"""
        if not movie_data.get('genres'):
            return []

        try:

            genre_name = movie_data['genres'].split(',')[0].strip()

            url = f"https://api.themoviedb.org/3/discover/movie?with_genres={genre_name}&sort_by=popularity.desc"
            response = self.scraper._make_request(url)
            if response and response.status_code == 200:
                return response.json().get('results', [])[:3]
            return []
        except Exception as e:
            logger.warning(f"Failed to get popular in genre: {e}")
            return []

    def _format_fallback_recommendations(self, movies: List[Dict]) -> str:
        """Format fallback recommendations from popular movies"""
        if not movies:
            return "No recommendations available at this time."

        result = "\nPopular movies you might enjoy:\n"
        for i, movie in enumerate(movies, 1):
            title = movie.get('title', 'Unknown')
            year = movie.get('release_date', '')[:4] if movie.get('release_date') else 'Unknown'
            result += f"{i}. {title} ({year})\n"

        return result

    def _get_fallback_recommendations(self, movie_data: Dict) -> str:
        msg = f"Couldn't find similar movies for {movie_data['title']} in our database.\n\n"

        if movie_data.get('genres'):
            primary_genre = movie_data['genres'].split(',')[0].strip()
            msg += f"Try searching for other {primary_genre} movies "

            if movie_data.get('original_language'):
                msg += f"in {movie_data['original_language'].upper()} "

            msg += "or check back later as we're constantly updating our collection."
        else:
            msg += "We're constantly adding new movies to our database. Please check back later!"

        return msg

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

    @timeit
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

    @timeit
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