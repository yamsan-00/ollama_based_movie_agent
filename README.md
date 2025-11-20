# Movie Chatbot System 🎬

A comprehensive movie information and recommendation system that combines TMDB API data with AI-powered chatbot capabilities.

![Python](https://img.shields.io/badge/Python-3.8+-blue.svg)
![MySQL](https://img.shields.io/badge/MySQL-8.0+-orange.svg)
![Streamlit](https://img.shields.io/badge/Streamlit-1.28+-red.svg)
![License](https://img.shields.io/badge/License-Educational-green.svg)

## 📋 Table of Contents

- [Features](#features)
- [Demo](#demo)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [Project Structure](#project-structure)
- [API Keys Setup](#api-keys-setup)
- [Advanced Features](#advanced-features)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)
- [License](#license)

## ✨ Features

### 🎯 Core Functionality
- **Movie Search** - Find detailed information about any movie
- **AI Chatbot** - Natural language conversations about movies
- **Smart Recommendations** - Personalized movie suggestions based on your preferences
- **Multi-source Data** - Combines database and real-time TMDB API data
- **Streaming Info** - Shows where movies are available to watch

### 🤖 AI Capabilities
- **Intent Recognition** - Automatically detects what type of movie query you have
- **Natural Language Processing** - Chat naturally about movies
- **Personalized Responses** - Context-aware movie recommendations
- **Multiple Output Formats** - Choose between chatbot-style or structured metadata

### 🗄️ Data Management
- **MySQL Database** - Efficient storage and retrieval of movie data
- **Intelligent Caching** - Reduces API calls and improves performance
- **Background Scraping** - Automatic updates of new and popular movies
- **Similarity Matching** - Advanced algorithm for finding related movies

## 🎥 Demo

```bash
# Example interactions:
User: "Tell me about Inception"
Bot: [Provides detailed movie information, cast, plot, ratings]

User: "Recommend movies like The Matrix"
Bot: [Suggests similar sci-fi action movies with explanations]

User: "What are the best Christopher Nolan movies?"
Bot: [Lists top-rated Nolan films with insights]
```

## 📦 Prerequisites

Before you begin, ensure you have the following installed:

- **Python 3.8+**
- **MySQL Server 8.0+**
- **Ollama** (for local LLM) OR **OpenAI API key**
- **Git**

## 🚀 Installation

### 1. Clone the Repository

```bash
git clone https://github.com/yourusername/movie-chatbot-system.git
cd movie-chatbot-system
```

### 2. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 3. Set Up MySQL Database

```sql
CREATE DATABASE media_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 4. Configure Environment Variables

Create a `.env` file in the project root:

```env
# TMDB API Configuration
TMDB_API_KEY=your_tmdb_api_key_here

# Database Configuration
MYSQL_HOST=localhost
MYSQL_DATABASE=media_db
MYSQL_USER=root
MYSQL_PASSWORD=your_mysql_password
MYSQL_PORT=3306

# AI Model Configuration
OLLAMA_MODEL=llama3
OLLAMA_BASE_URL=http://localhost:11434

# Optional: OpenAI Configuration (alternative to Ollama)
OPENAI_API_KEY=your_openai_key

# System Configuration
VERBOSE_LOGGING=False
MAX_INPUT_ATTEMPTS=3
CACHE_EXPIRY_SECONDS=3600
```

### 5. Set Up AI Model

**Option A: Ollama (Recommended - Free & Local)**

```bash
# Install Ollama
curl -fsSL https://ollama.ai/install.sh | sh

# Pull the LLaMA 3 model
ollama pull llama3

# Start Ollama service
ollama serve
```

**Option B: OpenAI (Paid)**

- Get your API key from [OpenAI Platform](https://platform.openai.com/api-keys)
- Add it to your `.env` file

## ⚙️ Configuration

### System Settings

Edit `config.py` to customize:

```python
VERBOSE_LOGGING = False      # Enable detailed logs
MAX_INPUT_ATTEMPTS = 3       # User input retry limit
CACHE_EXPIRY_SECONDS = 3600  # API cache duration (1 hour)
```

### Database Schema

The system automatically creates these tables:
- `movies` - Main movie information
- `streaming_platforms` - Where to watch movies
- `similar_movies` - Movie similarity relationships
- `movie_recommendations` - Generated recommendations
- `scraping_history` - Background job logs

## 💻 Usage

### Command Line Interface

```bash
python main.py
```

**Sample Queries:**
- "Tell me about Inception"
- "Recommend movies like The Matrix"
- "What are the best Christopher Nolan movies?"
- "Show me popular action movies from 2023"
- "Where can I watch Avengers: Endgame?"

### Web Interface (Streamlit)

```bash
streamlit run app.py
```

Then open your browser at `http://localhost:8501`

## 📁 Project Structure

```
movie-chatbot-system/
├── 📄 app.py                 # Streamlit web interface
├── 📄 main.py               # CLI entry point
├── 📄 system.py             # Main system orchestrator
├── 📄 chatbot.py            # AI chatbot functionality
├── 📄 scraper.py            # TMDB API integration
├── 📄 database.py           # MySQL database operations
├── 📄 utils.py              # Utilities and helpers
├── 📄 config.py             # Configuration management
├── 📄 requirements.txt      # Python dependencies
├── 📄 .env                  # Environment variables (create this)
├── 📄 .gitignore           # Git ignore file
└── 📄 README.md            # This file
```

## 🔑 API Keys Setup

### TMDB API Key (Required)

1. Visit [The Movie Database](https://www.themoviedb.org/signup)
2. Create a free account
3. Navigate to Settings → API
4. Request an API key (select "Developer")
5. Copy your API key and add it to `.env`

**Rate Limits:** 40 requests per 10 seconds

### AI Model Setup (Choose One)

| Option | Cost | Setup Difficulty | Performance |
|--------|------|------------------|-------------|
| Ollama (LLaMA 3) | Free | Easy | Good |
| OpenAI GPT-4 | Paid | Very Easy | Excellent |

## 🚀 Advanced Features

### Background Scraping

The system automatically maintains fresh data:
- **New Movies**: Updates every 12 hours
- **Popular Movies**: Daily refresh at 3:00 AM
- **Similarity Data**: Continuous updates

### Performance Optimizations

- ⚡ Multi-threaded search operations
- 💾 Intelligent caching system
- 🔌 Database connection pooling
- ⏱️ Asynchronous background tasks

### Customization Options

```python
# In system.py, customize recommendation count
def get_recommendations(self, movie_title, num_recommendations=5):
    # Change num_recommendations default value
```

## 🐛 Troubleshooting

### Database Connection Failed

**Symptoms:** `Error: Cannot connect to MySQL database`

**Solutions:**
1. Verify MySQL service is running:
   ```bash
   sudo systemctl status mysql  # Linux
   brew services list           # macOS
   ```
2. Check credentials in `.env` file
3. Ensure database exists: `CREATE DATABASE media_db;`

### TMDB API Errors

**Symptoms:** `401 Unauthorized` or rate limit errors

**Solutions:**
1. Verify API key is valid and active
2. Check rate limits (40 requests/10 seconds)
3. Wait a few seconds and retry

### Ollama Not Responding

**Symptoms:** `Connection refused` or timeout errors

**Solutions:**
1. Start Ollama service: `ollama serve`
2. Verify model is downloaded: `ollama list`
3. Check base URL in `.env`: `http://localhost:11434`

### Module Import Errors

**Symptoms:** `ModuleNotFoundError`

**Solutions:**
```bash
pip install --upgrade pip
pip install -r requirements.txt
python --version  # Ensure Python 3.8+
```

### Logs

Check `movie_system.log` for detailed error information:

```bash
tail -f movie_system.log  # Watch logs in real-time
```

## 🤝 Contributing

We welcome contributions! Here's how:

1. **Fork** the repository
2. **Create** a feature branch (`git checkout -b feature/AmazingFeature`)
3. **Commit** your changes (`git commit -m 'Add some AmazingFeature'`)
4. **Push** to the branch (`git push origin feature/AmazingFeature`)
5. **Open** a Pull Request

### Development Guidelines

- Follow PEP 8 style guide
- Add docstrings to new functions
- Update tests for new features
- Document new environment variables

## 📝 License

This project is for **educational purposes**. Please respect:
- TMDB API [Terms of Service](https://www.themoviedb.org/terms-of-use)
- API usage limits and fair use policies
- Copyright laws regarding movie data

## 🙏 Acknowledgments

- [The Movie Database (TMDB)](https://www.themoviedb.org/) for movie data
- [Ollama](https://ollama.ai/) for local LLM capabilities
- [Streamlit](https://streamlit.io/) for the web interface

## 📞 Support

Having issues? Here's how to get help:

1. 📖 Check the [Troubleshooting](#troubleshooting) section
2. 📋 Review `movie_system.log` for errors
3. 🔍 Search [existing issues](https://github.com/yourusername/movie-chatbot-system/issues)
4. 🆕 [Open a new issue](https://github.com/yourusername/movie-chatbot-system/issues/new)

## 📊 Project Status

- ✅ Core functionality complete
- ✅ Web interface available
- ✅ Background scraping implemented

---

**Made with ❤️ by SanyamRajput**

**Enjoy exploring movies with your AI-powered chatbot!** 🎥✨

<div align="center">
  
[![GitHub stars](https://img.shields.io/github/stars/yourusername/movie-chatbot-system?style=social)](https://github.com/yourusername/movie-chatbot-system/stargazers)
[![GitHub forks](https://img.shields.io/github/forks/yourusername/movie-chatbot-system?style=social)](https://github.com/yourusername/movie-chatbot-system/network/members)
[![GitHub issues](https://img.shields.io/github/issues/yourusername/movie-chatbot-system)](https://github.com/yourusername/movie-chatbot-system/issues)

</div>
