# ICP Search - Two-Pass Contact Finder

A powerful two-pass scraper that finds organizations and their key decision-makers' contact information using Google Search and Azure OpenAI.

## How It Works

**Pass 1:** Search for organizations and extract key people (CTOs, CIOs, Innovation Officers, etc.)  
**Pass 2:** For each person found, search for their contact information (email, phone, LinkedIn, Twitter)

Results are saved **incrementally** - if interrupted, the script will resume from where it left off!

## Prerequisites

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Set Up Environment Variables

Create a `.env` file in this directory with the following variables:

```bash
# Required for Azure OpenAI (LLM extraction)
AZURE_OPENAI_API_KEY=your_azure_api_key
AZURE_OPENAI_RESOURCE_NAME=your_azure_resource_name
AZURE_OPENAI_GPT_4_1_DEPLOYMENT_NAME=gpt-4.1

# Required for Google Custom Search
GOOGLE_API_KEY=your_google_api_key
GOOGLE_SEARCH_ENGINE_ID=your_search_engine_id
```

#### Getting Google API Credentials:

1. **Google API Key:**

   - Go to https://console.cloud.google.com/apis/credentials
   - Create an API key
   - Enable "Custom Search API"

2. **Google Search Engine ID:**
   - Go to https://programmablesearchengine.google.com/
   - Create a new search engine
   - Choose "Search the entire web"
   - Copy the Search Engine ID (cx parameter)

## Usage

### Basic Usage (with defaults)

```bash
python two_pass_scraper.py
```

This will:

- Search for "law firm innovation"
- Check unlimited firms/pages
- Save results to `final_contacts.json`

### Custom Search Query

```bash
python two_pass_scraper.py \
  --query "corporate law firm technology" \
  --max-firms 10 \
  --max-pages 3 \
  --output my_contacts.json
```

### Command Line Arguments

- `--query` - Search query (default: "law firm innovation")
- `--max-firms` - Max number of firms to check (default: unlimited)
- `--max-pages` - Max Google search pages (default: unlimited)
- `--output` - Output JSON file (default: "final_contacts.json")

## Output Format

The script generates a JSON file with the following structure:

```json
{
  "search_type": "two_pass_incremental",
  "timestamp": "2025-10-27T10:30:00",
  "total_contacts": 25,
  "visited_firm_urls": ["https://...", "https://..."],
  "last_page_checked": 3,
  "contacts": [
    {
      "name": "John Doe",
      "firm": "Example Law Firm",
      "title": "Chief Innovation Officer",
      "email": "john.doe@example.com",
      "phone": "+1-555-123-4567",
      "linkedin": "https://linkedin.com/in/johndoe",
      "twitter": "@johndoe",
      "relevance": "Leads innovation initiatives",
      "firm_url": "https://example.com",
      "found_at": "2025-10-27T10:35:00"
    }
  ]
}
```

## Customization

### Changing What Organizations to Target

The script is currently configured to find **law firms**. To customize for other industries (e.g., hospitals, tech companies, restaurants), you need to edit the LLM prompts:

**Edit the `extract_people_from_page()` method** (around line 149):

- Change "LAW FIRM" to your target organization type
- Modify the job titles/roles you're looking for
- Update the relevance criteria

**Edit the `generate_next_search_query()` method** (around line 352):

- Customize the prompt to generate queries for your target industry
- Modify the example queries and focus areas
- Adjust practice areas, specialties, and keywords

### Example Customization for Tech Companies:

```python
# In extract_people_from_page():
prompt = f"""You are analyzing a webpage to find tech company contacts.

TASK:
1. Identify if this is a TECH COMPANY website (not a consultant)
2. Extract the COMPANY NAME
3. Find key decision makers: CTOs, VP Engineering, Head of Product, etc.
```

```python
# In generate_next_search_query():
prompt = f"""Generate a NEW search query that will find tech companies. Focus on:
- Different tech sectors (AI, SaaS, fintech, etc.)
- Different company stages (startup, scale-up, enterprise)
- Different regions/cities

Examples of good queries:
- "AI startup San Francisco"
- "SaaS company Seattle engineering"
- "fintech company New York CTO"
```

## Resuming Interrupted Searches

If the script is interrupted, simply run it again with the **same output file**. It will:

- Load existing contacts
- Skip already-visited firms
- Resume from the last search page checked

## Rate Limiting

The script includes built-in delays to respect API rate limits:

- 0.5s between individual page scrapes
- 1s between contact searches
- 2s between search result pages

## Troubleshooting

### "403 Forbidden" Error

- Check that your `GOOGLE_API_KEY` and `GOOGLE_SEARCH_ENGINE_ID` are correct
- Verify that the Custom Search API is enabled in your Google Cloud Console
- Check your API quota limits

### "No module named 'dotenv'" Error

- Run `pip install -r requirements.txt`

### No Results Found

- Verify your `.env` file exists and contains all required variables
- Check that you have API quota remaining
- Try a more specific search query

## License

MIT License - See LICENSE file for details
