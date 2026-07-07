#!/usr/bin/env python
# Copyright (c) 2019-2026 by The Software Cobbler.
#
# Author(s):
#    Bob Schumaker <cobblers@pobox.com>
# pylint: disable=locally-disabled, line-too-long, bad-continuation
"""
Insert sections of code from the source into a Sphinx rst file for use
as example documentation. We add a new ".. source-block:: region-tag"
directive, since we know that the language is "python".

Usage:
    vaguely-literate [--verbose] [--debug] [--expand] [--output=OUTPUT] [--source=SOURCE | --single] [RSTFILE]

Arguments:
    RSTFILE             The reStructuredText source file. Defaults to SOURCE.rst

Options:
    --source=SOURCE     The python source file
    --single            There is no associated source file.
    --output=OUTPUT     Where to write the result. If not specified, RSTFILE is overwritten
    --expand            Expand any environment variables in each line
    --verbose           Make some noise
    --debug             Make a lot of noise
"""
import logging
import os
import re
from typing import Any, Dict, List, Optional

from werner import general
from werner.general.docopt import docopt, docopt_arguments
from werner.general.signals import GracefulExitApplication

DOCSTRING = '"""'
INDENT = "    "


class VaguelyLiterateApplication(GracefulExitApplication):
    """Process reStructuredText text file, inserting code from the associated
    source file, using Sphinx macros for formatting."""

    def __init__(
        self,
        documentation: str,
        source: Optional[str] = None,
        output: Optional[str] = None,
        single: bool = False,
        expand: bool = False,
        verbose: bool = False,
        debug: bool = False,
        logger: Optional[logging.Logger] = None,
    ):
        super(VaguelyLiterateApplication, self).__init__(
            verbose=verbose,
            debug=debug,
            logger=logger or logging.getLogger(self.__class__.__name__),
        )
        self.documentation = documentation
        self.source = source
        self.output = output
        self.single = single
        self.expand = expand
        self.start_region = re.compile(r"^[\s{]*#\s*region\s+(\w+)")
        self.end_region = re.compile(r"^[\s{]*#\s*endregion")
        self.source_specifier = re.compile(r"^.. source::\s*(\w*)")
        self.code_block = re.compile(r"^.. source-block::\s+(\w+):*(\w*)")
        self.include_file = re.compile(r"^.. include-block:*(\w*):*(\w*)::\s+([^\s]+)")
        self.header_line = re.compile(r".. header(\d+)::\s+(.*)")
        self.header_markers = ("#", "*", "=", "-", "^", '"')
        self.extract_lines = re.compile(r"^\s+:extract-lines:\s+(\d+)\s*,\s*(\d+)")
        self.highlight_directive = ".. highlight:: {}"
        self.current_highlight = None
        self.codeblock_directive = ".. code-block:: {}"
        self.include_blocks = {}

    def collect_blocks(self, source_path: Optional[str] = None) -> Dict[str, Any]:
        """Get all of the region/endregion blocks from source_path."""
        source_path = source_path or self.source
        if not source_path:
            return {}
        source_block = []
        current_region = None
        current_lines = []
        with open(source_path, "rt") as handle:
            blocks = {}
            for line in handle:
                line = line.rstrip()
                match = self.start_region.match(line)
                if match:
                    if current_region:
                        blocks[current_region] = current_lines
                        current_lines = []
                    current_region = match.group(1)
                    continue
                match = self.end_region.match(line)
                if match:
                    if current_region:
                        blocks[current_region] = current_lines
                    current_lines = []
                    current_region = None
                    continue
                if current_region:
                    current_lines.append(line)
                source_block.append(line)

        if current_region:
            blocks[current_region] = current_lines
        blocks["source"] = source_block

        for tag in blocks:
            block = blocks[tag]
            if block[0].startswith(DOCSTRING):
                block[0] = block[0][3:]
            if block[-1] == DOCSTRING:
                block = block[0:-1]
            while not block[0]:
                block = block[1:]
            while not block[-1]:
                block = block[0:-1]
            for idx, line in enumerate(block):
                block[idx] = INDENT + line
            blocks[tag] = block
        return blocks

    def determine_path(self, path: str) -> Optional[str]:
        """Turn path into an explicit path pointing at a file.
        Return None if the file can't be found.
        """
        if os.path.exists(path):
            return path
        # If it's an absolute path and we can't find it...
        if path.startswith(os.path.sep):
            return None

        for adjacent in [self.output, self.source, self.documentation]:
            if not adjacent:
                continue
            test_path = os.path.join(os.path.dirname(adjacent), path)
            test_path = os.path.realpath(test_path)
            if os.path.exists(test_path):
                return test_path
        return None

    def load_include_blocks(self, path: str) -> Dict[str, Any]:
        """Process the specified file and extract code blocks."""
        if path not in self.include_blocks:
            self.include_blocks[path] = self.collect_blocks(source_path=path)
        return self.include_blocks[path]

    @staticmethod
    def ensure_blankline(lines: List[str]) -> None:
        """Make sure that the last line is blank."""
        if lines[-1]:
            lines.append("")

    def emit_codeblock(
        self, lines: List[str], language: str, highlight: bool = False
    ) -> None:
        """Emit a Sphinx code-block directive, and an appropriate
        highlight change if requested.
        """
        if highlight and self.current_highlight != language:
            lines.append(self.highlight_directive.format(language))
            self.current_highlight = language
        lines.append(self.codeblock_directive.format(language))

    def emit_header(self, lines: List[str], level: int, header: str) -> None:
        """Emit an appropriate header around the specified title."""
        if level < 1 or level > len(self.header_markers):
            marker = self.header_markers[0]
        else:
            marker = self.header_markers[level - 1]
        header = header.strip()
        if self.expand:
            header = os.path.expandvars(header)
        if level < 3:
            lines.append(marker * len(header))
        lines.append(header)
        lines.append(marker * len(header))

    def failure(self, message: str, *args) -> None:
        """Log a failure and exit."""
        self.logger.error(message, *args)
        exit(1)

    def execute(self) -> None:
        """Insert the code sections into the rst documentation file."""
        if not self.source and not self.documentation:
            self.failure("At least one of --source or RSTFILE must be specified.")
        if not self.documentation:
            if self.single:
                self.failure("If --single is specified, an RST file is required.")
            self.source = os.path.realpath(self.source)
            self.documentation = os.path.join(
                os.path.dirname(self.source),
                os.path.basename(self.source.rsplit(".")[0]) + ".rst",
            )
        elif not self.single and not self.source:
            self.documentation = os.path.realpath(self.documentation)
            self.source = os.path.join(
                os.path.dirname(self.documentation),
                os.path.basename(self.documentation.rsplit(".")[0]),
            )
            if not os.path.exists(self.source):
                self.source += ".py"
        if not os.path.exists(self.documentation):
            self.failure(
                "The documentation file '%s' was not found.", self.documentation
            )
        if not self.single and not os.path.exists(self.source):
            self.failure("The source file '%s' was not found.", self.source)
        if self.output:
            self.output = os.path.realpath(self.output)

        blocks = self.collect_blocks()
        processed_lines = []
        current_block = None
        current_slice = None
        with open(self.documentation, mode="rt", encoding="utf8") as handle:
            for line in handle:
                line = line.rstrip("\n")
                match = self.source_specifier.match(line)
                if match:
                    self.source = match.group(1)
                    if not os.path.exists(self.source):
                        self.source += ".py"

                match = self.header_line.match(line)
                if match:
                    self.emit_header(
                        processed_lines, int(match.group(1)), match.group(2)
                    )
                    continue

                match = self.include_file.match(line)
                if match:
                    path = self.determine_path(match.group(3))
                    if path:
                        included_blocks = self.load_include_blocks(path)
                        include_block = match.group(2) or "source"
                        current_block = "inclusion"
                        blocks[current_block] = included_blocks[include_block]
                        self.emit_codeblock(processed_lines, match.group(1) or "text")
                    else:
                        processed_lines.append(
                            "File '{}' not found.".format(match.group(2))
                        )
                    continue

                match = self.code_block.match(line)
                if match:
                    current_block = match.group(1)
                    self.emit_codeblock(processed_lines, match.group(2) or "python")
                    continue

                if not line and current_block:
                    self.ensure_blankline(processed_lines)
                    if current_block in blocks:
                        block = blocks[current_block]
                        if current_slice:
                            block = block[current_slice]
                        processed_lines.extend(block)
                    else:
                        processed_lines.append(
                            "Block '{}' not found.".format(current_block)
                        )
                    self.ensure_blankline(processed_lines)
                    current_block = None
                    current_slice = None
                    continue

                if current_block:
                    match = self.extract_lines.match(line)
                    if match:
                        current_slice = slice(int(match.group(1)), int(match.group(2)))
                        continue

                # Interpolate environment variables
                if self.expand:
                    line = os.path.expandvars(line)

                processed_lines.append(line)

        if not self.output:
            self.logger.warning("Overwriting '%s", os.path.basename(self.documentation))
        output = self.output or self.documentation
        with open(output, "wt") as handle:
            handle.write("\n".join(processed_lines) + "\n")


def main():
    """Modify cloduform data with updated information."""
    arguments = docopt(__doc__)
    general.setup_logging(options=arguments)
    logger = logging.getLogger("vaguely-literate")

    kw_args = docopt_arguments(arguments)
    kw_args["logger"] = logger

    app = VaguelyLiterateApplication(arguments["RSTFILE"], **kw_args)
    app.run()


if __name__ == "__main__":
    main()
