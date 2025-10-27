"""
Two-Pass Law Firm Contact Finder
Pass 1: Find law firms and their key people
Pass 2: Search for each person's contact info
"""

import os
import json
import requests
import re
from typing import List, Dict, Any, Optional
from datetime import datetime
from openai import AzureOpenAI
from bs4 import BeautifulSoup
import time
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class TwoPassContactFinder:
    def __init__(
        self,
        google_api_key: str,
        google_search_engine_id: str,
        output_file: str = "contacts.json",
    ):
        """Initialize the two-pass finder"""
        self.google_api_key = google_api_key
        self.google_search_engine_id = google_search_engine_id
        self.google_base_url = "https://www.googleapis.com/customsearch/v1"
        self.output_file = output_file

        # Azure OpenAI setup
        self.azure_resource = os.getenv(
            "AZURE_OPENAI_RESOURCE_NAME", "givance-resource"
        )
        self.azure_api_key = os.getenv("AZURE_OPENAI_API_KEY")
        self.azure_deployment = os.getenv(
            "AZURE_OPENAI_GPT_4_1_DEPLOYMENT_NAME", "gpt-4.1"
        )

        self.llm_client = AzureOpenAI(
            api_version="2024-02-15-preview",
            azure_endpoint=f"https://{self.azure_resource}.openai.azure.com",
            api_key=self.azure_api_key,
        )

    def load_existing_contacts(self) -> tuple[List[Dict[str, Any]], set[str], int]:
        """Load existing contacts and progress tracking from output file if it exists

        Returns:
            (contacts, visited_firm_urls, last_page_checked)
        """
        if os.path.exists(self.output_file):
            try:
                with open(self.output_file, "r") as f:
                    data = json.load(f)
                    contacts = data.get("contacts", [])
                    visited_firm_urls = set(data.get("visited_firm_urls", []))
                    last_page_checked = data.get("last_page_checked", 0)
                    print(
                        f"📂 Loaded {len(contacts)} existing contacts from {self.output_file}"
                    )
                    print(f"   Already visited {len(visited_firm_urls)} firm URLs")
                    print(f"   Last search page checked: {last_page_checked}")
                    return contacts, visited_firm_urls, last_page_checked
            except Exception as e:
                print(f"⚠️  Error loading existing contacts: {e}")
                return [], set(), 0
        return [], set(), 0

    def save_contact(
        self,
        contact: Dict[str, Any],
        all_contacts: List[Dict[str, Any]],
        visited_firm_urls: set[str],
        last_page_checked: int,
    ):
        """Save a single contact immediately with progress tracking"""
        all_contacts.append(contact)

        output_data = {
            "search_type": "two_pass_incremental",
            "timestamp": datetime.now().isoformat(),
            "total_contacts": len(all_contacts),
            "visited_firm_urls": list(visited_firm_urls),
            "last_page_checked": last_page_checked,
            "contacts": all_contacts,
        }

        try:
            with open(self.output_file, "w") as f:
                json.dump(output_data, f, indent=2)
            print(
                f"    💾 Saved to {self.output_file} (total: {len(all_contacts)} contacts)"
            )
        except Exception as e:
            print(f"    ❌ Error saving contact: {e}")

    def google_search(self, query: str, start_index: int = 1) -> List[Dict[str, Any]]:
        """Perform Google search with pagination support"""
        print(f"  🔍 Searching: '{query}' (page {(start_index-1)//10 + 1})")

        params = {
            "key": self.google_api_key,
            "cx": self.google_search_engine_id,
            "q": query,
            "num": 10,
            "start": start_index,
        }

        try:
            response = requests.get(self.google_base_url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            results = data.get("items", [])
            total_results = data.get("searchInformation", {}).get("totalResults", "0")
            print(
                f"    ✅ Found {len(results)} results (total available: {total_results})"
            )
            return results
        except Exception as e:
            print(f"    ❌ Search error: {e}")
            return []

    def scrape_page(self, url: str) -> str:
        """Scrape a webpage and return text content"""
        print(f"  📄 Scraping: {url}")

        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
            }
            response = requests.get(url, headers=headers, timeout=15)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")
            for script in soup(["script", "style"]):
                script.decompose()

            text = soup.get_text(separator=" ", strip=True)
            return text[:15000]  # Return first 15k chars

        except Exception as e:
            print(f"    ⚠️  Scraping error: {e}")
            return ""

    def extract_people_from_page(self, text: str, url: str) -> Dict[str, Any]:
        """Use LLM to extract firm name and key people from a page"""
        print(f"    🤖 Extracting people with LLM...")

        prompt = f"""You are analyzing a webpage to find law firm innovation contacts.

URL: {url}

Page Content:
{text[:8000]}

TASK:
1. Identify if this is a LAW FIRM website (not a tech vendor, not a consultant)
2. Extract the LAW FIRM NAME
3. Find key decision makers: CTOs, CIOs, Managing Partners, Innovation Officers, Technology Partners, Digital Transformation leads

Return JSON:
{{
  "is_law_firm": true/false,
  "firm_name": "Name of the law firm" or null,
  "people": [
    {{
      "name": "Full Name",
      "title": "Job Title",
      "relevance": "Why they matter"
    }}
  ]
}}

Return ONLY JSON, no other text."""

        try:
            response = self.llm_client.chat.completions.create(
                model=self.azure_deployment,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a precise information extractor. Return only valid JSON.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=1000,
            )

            result_text = response.choices[0].message.content.strip()
            result_text = re.sub(r"```json\n?", "", result_text)
            result_text = re.sub(r"```\n?", "", result_text)

            data = json.loads(result_text)

            if data.get("is_law_firm") and data.get("people"):
                print(
                    f"    ✅ Found {len(data['people'])} people at {data.get('firm_name')}"
                )
            else:
                print(f"    ⏭️  Not a law firm or no people found")

            return data

        except Exception as e:
            print(f"    ❌ Extraction error: {e}")
            return {"is_law_firm": False, "firm_name": None, "people": []}

    def search_person_contact_info(
        self, person_name: str, firm_name: str
    ) -> Dict[str, Any]:
        """Search for a specific person's contact information"""
        print(f"\n  👤 Searching contact info for: {person_name} at {firm_name}")

        # Try multiple search queries
        queries = [
            f'"{person_name}" "{firm_name}" email',
            f'"{person_name}" "{firm_name}" linkedin',
            f'"{person_name}" "{firm_name}" contact',
            f'"{person_name}" {firm_name} profile',
        ]

        all_content = []

        for query in queries[:2]:  # Try first 2 queries
            results = self.google_search(query)

            for result in results[:3]:  # Check top 3 results per query
                url = result.get("link", "")
                if not url:
                    continue

                # Scrape the page
                content = self.scrape_page(url)
                if content:
                    all_content.append({"url": url, "content": content})

                time.sleep(0.5)  # Rate limit

        # Now use LLM to extract contact info from all scraped content
        if all_content:
            contact_info = self.extract_contact_info_with_llm(
                person_name, firm_name, all_content
            )
            return contact_info

        return {
            "name": person_name,
            "firm": firm_name,
            "email": None,
            "phone": None,
            "linkedin": None,
            "twitter": None,
        }

    def extract_contact_info_with_llm(
        self, person_name: str, firm_name: str, scraped_pages: List[Dict]
    ) -> Dict[str, Any]:
        """Use LLM to extract contact info from scraped pages"""
        print(f"    🤖 Extracting contact info from {len(scraped_pages)} pages...")

        # Combine all content
        combined_text = "\n\n---PAGE BREAK---\n\n".join(
            [f"URL: {page['url']}\n{page['content'][:3000]}" for page in scraped_pages]
        )

        prompt = f"""You are extracting REAL contact information for a specific person.

PERSON: {person_name}
FIRM: {firm_name}

Content from multiple pages:
{combined_text[:10000]}

TASK: Find THIS PERSON's contact information:
- Email address
- Phone number
- LinkedIn profile URL
- Twitter/X handle

Look for patterns like:
- email@firm.com
- +1-xxx-xxx-xxxx
- linkedin.com/in/username
- @twitterhandle

Return JSON:
{{
  "name": "{person_name}",
  "firm": "{firm_name}",
  "email": "actual@email.com or null",
  "phone": "+1-xxx-xxx-xxxx or null",
  "linkedin": "https://linkedin.com/in/username or null",
  "twitter": "@handle or null"
}}

Return ONLY JSON."""

        try:
            response = self.llm_client.chat.completions.create(
                model=self.azure_deployment,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a precise contact extractor. Return only valid JSON.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=500,
            )

            result_text = response.choices[0].message.content.strip()
            result_text = re.sub(r"```json\n?", "", result_text)
            result_text = re.sub(r"```\n?", "", result_text)

            contact_info = json.loads(result_text)

            # Print what we found
            found_items = []
            if contact_info.get("email"):
                found_items.append(f"📧 {contact_info['email']}")
            if contact_info.get("phone"):
                found_items.append(f"📞 {contact_info['phone']}")
            if contact_info.get("linkedin"):
                found_items.append(f"🔗 LinkedIn")
            if contact_info.get("twitter"):
                found_items.append(f"🐦 {contact_info['twitter']}")

            if found_items:
                print(f"    ✅ Found: {', '.join(found_items)}")
            else:
                print(f"    ⚠️  No contact info found")

            return contact_info

        except Exception as e:
            print(f"    ❌ Contact extraction error: {e}")
            return {
                "name": person_name,
                "firm": firm_name,
                "email": None,
                "phone": None,
                "linkedin": None,
                "twitter": None,
            }

    def generate_next_search_query(
        self, previous_queries: List[str], firms_found: int
    ) -> str:
        """Use LLM to generate the next search query for finding law firms"""

        previous_queries_text = "\n".join(
            [f"- {q}" for q in previous_queries[-10:]]
        )  # Last 10 queries

        prompt = f"""You are helping find law firms and their contacts. Generate a new Google search query to find different law firms.

Previous queries used (avoid repeating these exact ones):
{previous_queries_text}

Current progress: Found {firms_found} firms so far.

Generate a NEW search query that will find law firms. Focus on:
- Different practice areas (corporate, litigation, IP, employment, etc.)
- Different firm sizes (BigLaw, mid-size, boutique)
- Different specialties (tech law, healthcare, finance, etc.)
- Different regions/cities
- Different keywords (attorneys, lawyers, legal services, etc.)

Return ONLY the search query, nothing else. Make it specific enough to find law firms but different from previous queries.

Examples of good queries:
- "corporate law firm Silicon Valley"
- "employment litigation attorneys Chicago" 
- "intellectual property law firm Boston"
- "healthcare law attorneys New York"
- "boutique law firm Los Angeles"

Your new query:"""

        try:
            response = self.llm_client.chat.completions.create(
                model=self.azure_deployment,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=50,
                temperature=0.8,
            )

            new_query = response.choices[0].message.content.strip().strip('"')
            print(f"🤖 LLM generated new search query: '{new_query}'")
            return new_query

        except Exception as e:
            print(f"⚠️  Error generating query with LLM: {e}")
            # Fallback queries if LLM fails
            fallback_queries = [
                "corporate law firm",
                "litigation attorneys",
                "intellectual property lawyers",
                "employment law firm",
                "healthcare attorneys",
                "real estate law firm",
                "tax attorneys",
                "bankruptcy lawyers",
                "securities law firm",
                "immigration attorneys",
            ]
            return fallback_queries[len(previous_queries) % len(fallback_queries)]

    def run(
        self,
        initial_query: str = "law firm innovation",
        max_firms: int = 10,
        max_pages: int = 3,
    ):
        """Run the two-pass search with pagination"""
        print(f"\n{'='*80}")
        print(f"🤖 TWO-PASS LAW FIRM CONTACT FINDER")
        print(f"{'='*80}\n")

        # PASS 1: Find law firms and their people
        print(f"\n{'─'*80}")
        print(f"PASS 1: Finding law firms and key people (up to {max_pages} pages)")
        print(f"{'─'*80}\n")

        # Load existing progress
        all_contacts, visited_firm_urls, last_page_checked = (
            self.load_existing_contacts()
        )

        firms_and_people = []

        # Start from the next page after the last one checked
        start_page = last_page_checked
        print(f"▶️  Starting from page {start_page + 1} (resuming from last run)")

        # Search multiple pages
        for page in range(start_page, start_page + max_pages):
            start_index = page * 10 + 1
            current_page_num = page + 1

            print(f"\n📄 Searching page {current_page_num}...")
            search_results = self.google_search(initial_query, start_index)

            if not search_results:
                print(f"  ⚠️  No more results, stopping pagination")
                break

            for result in search_results:
                # Stop if we've checked enough firms
                if len(firms_and_people) >= max_firms:
                    print(
                        f"\n✅ Reached max_firms limit ({max_firms}), stopping search"
                    )
                    break

                url = result.get("link", "")
                title = result.get("title", "")

                if not url:
                    continue

                # Skip if we've already visited this firm URL
                if url in visited_firm_urls:
                    print(f"\n🏢 Skipping (already visited): {title}")
                    continue

                print(f"\n🏢 Checking: {title}")
                visited_firm_urls.add(url)

                # Scrape the page
                page_content = self.scrape_page(url)

                if not page_content:
                    continue

                # Extract people
                data = self.extract_people_from_page(page_content, url)

                if data.get("is_law_firm") and data.get("people"):
                    firms_and_people.append(
                        {
                            "firm_name": data.get("firm_name"),
                            "firm_url": url,
                            "people": data.get("people"),
                        }
                    )

                time.sleep(1)  # Rate limit

            # Update last page checked after completing this page
            last_page_checked = current_page_num

            # Break outer loop if we've reached max firms
            if len(firms_and_people) >= max_firms:
                break

            time.sleep(2)  # Extra delay between pages

        print(f"\n{'─'*80}")
        print(
            f"✅ PASS 1 COMPLETE: Found {len(firms_and_people)} law firms with {sum(len(f['people']) for f in firms_and_people)} people"
        )
        print(f"{'─'*80}\n")

        # PASS 2: Search for each person's contact info
        print(f"\n{'─'*80}")
        print(f"PASS 2: Searching for individual contact information")
        print(f"{'─'*80}\n")

        # Get list of already processed people to avoid duplicates
        existing_names = {f"{c.get('name')} {c.get('firm')}" for c in all_contacts}

        for firm_data in firms_and_people:
            firm_name = firm_data["firm_name"]
            print(f"\n🏢 {firm_name}")

            for person in firm_data["people"]:
                person_name = person["name"]

                # Skip if already processed
                person_key = f"{person_name} {firm_name}"
                if person_key in existing_names:
                    print(f"  ⏭️  {person_name} already in database, skipping...")
                    continue

                # Search for this person's contact info
                print(f"  🔎 Starting search for {person_name}...")
                contact_info = self.search_person_contact_info(person_name, firm_name)
                print(f"  ✓ Search complete for {person_name}")

                # Add additional info
                contact_info["title"] = person.get("title")
                contact_info["relevance"] = person.get("relevance")
                contact_info["firm_url"] = firm_data["firm_url"]
                contact_info["found_at"] = datetime.now().isoformat()

                # Save immediately after finding each contact
                print(f"  💾 Saving {person_name} to file...")
                self.save_contact(
                    contact_info, all_contacts, visited_firm_urls, last_page_checked
                )
                existing_names.add(person_key)
                print(f"  ✅ Successfully saved {person_name}!")

                time.sleep(1)  # Rate limit

        print(f"\n{'='*80}")
        print(f"✅ COMPLETE")
        print(f"  Total firms: {len(firms_and_people)}")
        print(f"  Total contacts: {len(all_contacts)}")
        print(
            f"  Contacts with email: {sum(1 for c in all_contacts if c.get('email'))}"
        )
        print(
            f"  Contacts with LinkedIn: {sum(1 for c in all_contacts if c.get('linkedin'))}"
        )
        print(f"  📁 Output file: {self.output_file}")
        print(f"{'='*80}")

        return all_contacts


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Two-pass law firm contact finder with incremental saving"
    )
    parser.add_argument(
        "--query", default="law firm innovation", help="Initial search query"
    )
    parser.add_argument(
        "--max-firms",
        type=int,
        default=None,
        help="Max firms to check (None = unlimited)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Max Google search pages to check (None = unlimited)",
    )
    parser.add_argument(
        "--output",
        default="final_contacts.json",
        help="Output file (will append to existing)",
    )

    args = parser.parse_args()

    google_api_key = os.getenv("GOOGLE_API_KEY")
    google_search_engine_id = os.getenv("GOOGLE_SEARCH_ENGINE_ID")

    finder = TwoPassContactFinder(google_api_key, google_search_engine_id, args.output)

    # Use large defaults if None
    max_firms = args.max_firms if args.max_firms is not None else 999999
    max_pages = args.max_pages if args.max_pages is not None else 999999

    contacts = finder.run(args.query, max_firms, max_pages)

    print(f"\n💾 All contacts saved to {args.output}")


if __name__ == "__main__":
    main()
