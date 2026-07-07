#!/usr/bin/env python
#
# Copyright (c) 2019-2026 by The Software Cobbler.
#
# Author(s):
#   Bob Schumaker <cobblers@pobox.com>
#
# pylint: disable=locally-disabled, line-too-long, invalid-name
import argparse
import glob
import logging
import os
import re
import shutil
from collections import Counter
from typing import Dict, List, Optional, Set, Tuple

import nltk
from nltk.corpus import stopwords

# Set up logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


class RstIndexGenerator:
    """Class for generating index directives in reStructuredText files."""

    IGNORED_TERMS = ["http", "https", "single"]
    WIPED_MARKER = "_W_I_P_E_D_"

    def __init__(
        self,
        directory: Optional[str] = None,
        min_freq: int = 3,
        max_terms: int = 50,
        create_backup: bool = True,
        dry_run: bool = False,
        verbose: bool = False,
    ):
        """Initialize the RST index generator.

        Args:
            directory: Directory containing RST files
            min_freq: Minimum frequency for a term to be considered significant
            max_terms: Maximum number of terms to index
            create_backup: Whether to create backup files before modifying
            dry_run: Show what would be done without making changes
            verbose: Enable verbose logging
        """
        self.directory = directory
        self.min_freq = min_freq
        self.max_terms = max_terms
        self.create_backup = create_backup
        self.dry_run = dry_run

        # Statistics
        self.files_processed = 0
        self.files_updated = 0

        # Configure logger
        self.logger = logger
        if verbose:
            self.logger.setLevel(logging.DEBUG)

        # Regex pattern to match inline directives: :directive-name:`content`
        self._inline_directive_pattern = re.compile(
            r":[a-zA-Z0-9_-]+:`([^`]*)(<[^>]+>)?`"
        )
        self._emphasis_pattern = re.compile(r"\*[^\*]+\*")
        self._section_header_markers = set("#*=-^\"")

    def backup_file(self, file_path: str) -> bool:
        """Create a backup of a file before modifying it."""
        backup_path = file_path + ".bak"
        try:
            shutil.copy2(file_path, backup_path)
            self.logger.info(f"Created backup: {backup_path}")
            return True
        except Exception as e:
            self.logger.error(f"Error creating backup for {file_path}: {str(e)}")
            return False

    def hide_directives(self, line: str) -> Tuple[str, List[str]]:
        """Replace all directives with underscores, and return enough information to
        put them back."""
        wiped_directives: List[str] = []
        for pattern in (self._inline_directive_pattern, self._emphasis_pattern):
            match = pattern.search(line)
            while match:
                chop1 = slice(0, match.start())
                chop2 = slice(match.end(), None)
                line = (
                    line[chop1]
                    + f"{self.WIPED_MARKER}_{len(wiped_directives)}_"
                    + line[chop2]
                )
                wiped_directives.append(match.group(0))
                # Check for another match in the modified line
                match = pattern.search(line)
        return line, wiped_directives

    def show_directives(self, line: str, wiped_directives: List[str]) -> str:
        """Assume we have the same ordering."""
        for idx, wiped in enumerate(wiped_directives):
            line = line.replace(f"{self.WIPED_MARKER}_{idx}_", wiped, 1)
        return line

    def remove_directives(
        self, lines: List[str], just_index: bool = False, preserve_lines: bool = True
    ) -> List[str]:
        """Remove index directives, optionally preserving line numbers."""
        cleaned_lines = []
        skip_until_indent = None

        if just_index:
            inline_directive_pattern = re.compile(r":index:`([^`]*)(<[^>]+>)?`")
        else:
            inline_directive_pattern = self._inline_directive_pattern

        if just_index:
            directive_check = "index::"
        else:
            directive_check = "::"
        for line in lines:
            if skip_until_indent is not None:
                # We're inside a directive block
                if not line.strip():  # Empty line
                    if preserve_lines:
                        cleaned_lines.append("\n")
                    continue

                indent = len(line) - len(line.lstrip())
                if indent <= skip_until_indent:
                    # We've reached the end of the directive block
                    skip_until_indent = None
                elif preserve_lines:
                    # Still in the directive block, skip
                    cleaned_lines.append("\n")
                    continue

            # Check if this line starts a directive
            stripped = line.lstrip()
            if stripped.startswith(".. ") and directive_check in stripped:
                # This is a directive we want to strip out, get its indentation
                indent = len(line) - len(stripped)
                skip_until_indent = indent
                if preserve_lines:
                    cleaned_lines.append("\n")
                continue

            # Regular line, remove any inline directives and add it
            if skip_until_indent is None:
                match = inline_directive_pattern.search(line)
                while match:
                    chop1 = slice(0, match.start())
                    chop2 = slice(match.end(), None)
                    if just_index:
                        # Special case for :index:`...` directives
                        # Remove the directive but keep the content
                        content = match.group(1).split("<")[0]
                        line = line[chop1] + content + line[chop2]
                    else:
                        # Remove the inline directive
                        line = line[chop1] + line[chop2]
                    # Check for another match in the modified line
                    match = inline_directive_pattern.search(line)
                cleaned_lines.append(line)

        return cleaned_lines

    def extract_text_from_rst(self, file_path: str) -> str:
        """Extract plain text content from an RST file."""
        try:
            # Read the input file
            with open(file_path, "r", encoding="utf-8") as file:
                lines = file.readlines()

            cleaned_lines = self.remove_directives(lines, preserve_lines=True)
            return "".join(cleaned_lines)
        except Exception as e:
            self.logger.error(f"Error extracting text from {file_path}: {str(e)}")
            return ""

    def tokenize_and_clean(self, text: str) -> List[str]:
        """Tokenize text and remove punctuation and stopwords."""
        # Download required NLTK data if not already present
        try:
            nltk.data.find("tokenizers/punkt")
        except LookupError:
            nltk.download("punkt")

        try:
            nltk.data.find("tokenizers/punkt_tab")
        except LookupError:
            nltk.download("punkt_tab")

        try:
            nltk.data.find("corpora/stopwords")
        except LookupError:
            nltk.download("stopwords")

        # Tokenize
        tokens = nltk.word_tokenize(text.lower())

        # Remove punctuation and stopwords
        stop_words: Set[str] = set(stopwords.words("english"))
        tokens = [
            token
            for token in tokens
            if token.isalpha()
            and token not in stop_words
            and len(token) > 2
            and token not in self.IGNORED_TERMS
        ]

        return tokens

    def find_significant_terms(self, all_tokens: List[str]) -> List[str]:
        """Find significant terms in the tokenized text."""
        # Count term frequencies
        term_freq: Counter = Counter(all_tokens)

        # Get the most common terms
        significant_terms: List[str] = [
            term for term, freq in term_freq.most_common(100) if freq >= self.min_freq
        ]

        # Limit to max_terms
        return significant_terms[: self.max_terms]

    def find_existing_index_terms(self, lines: List[str]) -> Set[str]:
        """Find terms that already have index directives in the file."""
        existing_terms: Set[str] = set()
        for line in lines:
            if re.match(r"^\s*\.\.\s+index::\s+", line):
                # Extract term from index directive
                term_match = re.search(r"index::\s+(\w+)", line)
                if term_match:
                    existing_terms.add(term_match.group(1).lower())
        return existing_terms

    def _is_section_header(self, line: str) -> bool:
        """Is this line likely to be a section header marker?"""
        line = line.strip()
        return len(set(line)) == 1 and line[0] in self._section_header_markers

    def find_term_locations(
        self, file_path: str, terms: List[str]
    ) -> Dict[str, List[int]]:
        """Find locations of terms in the file for indexing."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content: List[str] = f.readlines()

            term_locations: Dict[str, List[int]] = {}

            # Find existing index terms to avoid duplicates
            existing_terms: Set[str] = self.find_existing_index_terms(content)

            # Remove all of the existing index terms, we're replacing them
            content = self.remove_directives(
                content, just_index=True, preserve_lines=False
            )

            content_length_check = len(content) - 1
            for i, line in enumerate(content):
                if line.strip().startswith(".."):
                    continue
                if i < content_length_check:
                    if self._is_section_header(line):
                        continue
                    next_line = content[i + 1]
                    if self._is_section_header(next_line):
                        continue
                for term in terms:
                    # Skip if this term already has index directives
                    if term.lower() in existing_terms:
                        continue

                    pattern: str = r"\b" + re.escape(term) + r"\b"
                    match = re.search(pattern, line, re.IGNORECASE)
                    if match:
                        # Always store the term in lowercase
                        lowercase_term: str = match.group(0).lower()
                        if lowercase_term not in term_locations:
                            term_locations[lowercase_term] = []
                        term_locations[lowercase_term].append(i)

            return term_locations
        except Exception as e:
            self.logger.error(f"Error finding term locations in {file_path}: {str(e)}")
            return {}

    def insert_index_directives(
        self, file_path: str, term_locations: Dict[str, List[int]]
    ) -> bool:
        """Insert index directives into the RST file."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines: List[str] = f.readlines()

            # Remove all of the existing index terms, we're replacing them
            lines = self.remove_directives(lines, just_index=True, preserve_lines=False)

            # Group terms by location
            all_terms: Set[str] = set()
            location_terms: Dict[int, Set[str]] = {}
            for term, locations in term_locations.items():
                for loc in locations:
                    if loc not in location_terms:
                        location_terms[loc] = set()
                    location_terms[loc].add(term)
                    all_terms.add(term)

            # Process each location and its terms
            for loc, terms in sorted(location_terms.items()):
                line = lines[loc]
                line, wiped_directives = self.hide_directives(line)
                # Use the inline index directive for the first instance of each term
                for term in terms:
                    pattern: str = r"\b" + re.escape(term) + r"\b"
                    match = re.search(pattern, line, re.IGNORECASE)
                    if match:
                        # Replace the first occurrence of the term with the index directive
                        chop1 = slice(0, match.start())
                        chop2 = slice(match.end(), len(line))
                        # Replace the term with the index directive
                        index_directive = f":index:`{match.group(0)} <single: {term}>`"
                        end = line[chop2]
                        if len(end) == len(end.lstrip()):
                            index_directive += " "
                        line = line[chop1] + index_directive + end
                if wiped_directives:
                    line = self.show_directives(line, wiped_directives)
                lines[loc] = line

            # Handle directives with terms as well
            offset = 0
            for loc in range(len(lines)):
                adjusted_loc: int = loc + offset
                line = lines[adjusted_loc]
                if not line.strip().startswith(".."):
                    continue
                if "header" in line:
                    line = lines[adjusted_loc]
                    directive_terms = []
                    for term in all_terms:
                        pattern: str = r"\b" + re.escape(term) + r"\b"
                        match = re.search(pattern, line, re.IGNORECASE)
                        if match:
                            directive_terms.append(term)
                    # Create the index directive with all terms for this location
                    if directive_terms:
                        index_directive: str = (
                            f".. index:: {', '.join(sorted(directive_terms))}\n\n"
                        )
                        lines.insert(adjusted_loc, index_directive)
                        offset += 1

            # Write the modified content back to the file
            with open(file_path, "w", encoding="utf-8") as f:
                f.writelines(lines)

            return True
        except Exception as e:
            self.logger.error(
                f"Error inserting index directives in {file_path}: {str(e)}"
            )
            return False

    def process_rst_files(self) -> None:
        """Process all RST files in a directory."""
        try:
            # Find all RST files
            rst_files: List[str] = glob.glob(
                os.path.join(self.directory, "**", "*.rst"), recursive=True
            )

            rst_files = [file for file in rst_files if "index.rst" not in file]

            if not rst_files:
                self.logger.info(f"No RST files found in {self.directory}")
                return

            self.logger.info(f"Found {len(rst_files)} RST files")

            # Extract text from all files
            all_text: str = ""
            for file_path in rst_files:
                try:
                    all_text += self.extract_text_from_rst(file_path) + " "
                except Exception as e:
                    self.logger.error(
                        f"Error extracting text from {file_path}: {str(e)}"
                    )

            # Tokenize and clean text
            all_tokens: List[str] = self.tokenize_and_clean(all_text)

            # Find significant terms
            significant_terms: List[str] = self.find_significant_terms(all_tokens)

            self.logger.info(
                f"Identified {len(significant_terms)} significant terms: {', '.join(significant_terms)}"
            )

            # Process each file
            for file_path in rst_files:
                try:
                    # Find locations of significant terms in this file
                    term_locations: Dict[str, List[int]] = self.find_term_locations(
                        file_path, significant_terms
                    )

                    if term_locations:
                        if self.dry_run:
                            terms_to_add: str = ", ".join(term_locations.keys())
                            self.logger.info(
                                f"Would add index directives for terms: {terms_to_add} to {file_path}"
                            )
                            self.files_updated += 1
                        else:
                            # Create backup if requested
                            if self.create_backup:
                                if not self.backup_file(file_path):
                                    self.logger.warning(
                                        f"Skipping {file_path} due to backup failure"
                                    )
                                    continue

                            # Insert index directives
                            if self.insert_index_directives(file_path, term_locations):
                                self.logger.info(
                                    f"Added index directives to {file_path}"
                                )
                                self.files_updated += 1

                    self.files_processed += 1
                except Exception as e:
                    self.logger.error(f"Error processing {file_path}: {str(e)}")

            self.logger.info(
                f"Summary: Processed {self.files_processed} files, updated {self.files_updated} files"
            )
        except Exception as e:
            self.logger.error(f"Error processing RST files: {str(e)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate index directives in RST files based on NLTK concordance analysis"
    )
    parser.add_argument("directory", help="Directory containing RST files")
    parser.add_argument(
        "--min-freq",
        type=int,
        default=3,
        help="Minimum frequency for a term to be considered significant",
    )
    parser.add_argument(
        "--max-terms", type=int, default=50, help="Maximum number of terms to index"
    )
    parser.add_argument(
        "--no-backup", action="store_true", help="Skip creating backup files"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without making changes",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging")

    args = parser.parse_args()

    # Create an instance of RstIndexGenerator
    generator = RstIndexGenerator(
        directory=args.directory,
        min_freq=args.min_freq,
        max_terms=args.max_terms,
        create_backup=not args.no_backup,
        dry_run=args.dry_run,
        verbose=args.verbose,
    )

    # Process the RST files
    generator.process_rst_files()


if __name__ == "__main__":
    main()
