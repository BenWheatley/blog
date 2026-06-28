#!/usr/bin/python3
# -*- coding: utf-8 -*-

import os
import sys
import errno
import re
from datetime import datetime
import argparse
import rebuild_indexes

# Block-level HTML tags that must never be wrapped in <p>.
# Includes all HTML5 semantic/structural block elements.
_BLOCK_TAGS = {
    'address', 'article', 'aside', 'blockquote', 'canvas', 'dd', 'details',
    'dialog', 'div', 'dl', 'dt', 'fieldset', 'figcaption', 'figure', 'footer',
    'form', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'header', 'hgroup', 'hr',
    'li', 'main', 'nav', 'noscript', 'ol', 'p', 'pre', 'script', 'section',
    'style', 'summary', 'table', 'tbody', 'td', 'tfoot', 'th', 'thead', 'tr',
    'ul',
}

# Matches an opening or closing tag whose name is a block-level element.
_BLOCK_TAG_RE = re.compile(
    r'^\s*</?(' + '|'.join(_BLOCK_TAGS) + r')[\s>]',
    re.IGNORECASE,
)

# Matches a self-closing <auto .../> tag and captures the flags attribute value.
_AUTO_TAG_RE = re.compile(
    r'<auto\s+flags=["\']([^"\']*)["\'\s]*/?>',
    re.IGNORECASE,
)

# Matches a self-closing <toc /> tag (with optional whitespace).
_TOC_TAG_RE = re.compile(r'<toc\s*/>', re.IGNORECASE)

# Matches an h1–h6 opening tag, capturing level and any existing attributes.
_HEADING_RE = re.compile(
    r'(<h([1-6])([^>]*)>)(.*?)(</h[1-6]>)',
    re.IGNORECASE | re.DOTALL,
)


def _slugify(text):
    """Convert heading text to a URL-safe anchor id, Wikipedia-style.

    Strips inner HTML tags, collapses whitespace to underscores, and removes
    any character that is not alphanumeric, a hyphen, or an underscore.
    Duplicate anchors within a document are disambiguated with _2, _3, …
    (disambiguation is handled by the caller via the *seen* dict).
    """
    # Remove any inner HTML tags (e.g. <em>, <code>)
    text = re.sub(r'<[^>]+>', '', text)
    text = text.strip()
    # Replace runs of whitespace with underscores
    text = re.sub(r'\s+', '_', text)
    # Keep only word chars and hyphens (mirrors MediaWiki's algorithm)
    text = re.sub(r'[^\w\-]', '', text)
    return text


def _build_toc(headings):
    """Build a nested <ol> TOC from a list of (level, anchor, text) tuples.

    The outermost element is a <nav id="toc"> containing a nested <ol>.
    Nesting follows the actual heading levels, skipping gracefully if levels
    jump (e.g. h1 → h3).
    """
    if not headings:
        return ''

    lines = ['<nav id="toc">', '<ol>']
    prev_level = headings[0][0]

    for level, anchor, text in headings:
        # Strip inner tags for the TOC label (keep text readable)
        label = re.sub(r'<[^>]+>', '', text).strip()

        if level > prev_level:
            # Open nested list(s) for each step down
            for _ in range(level - prev_level):
                lines.append('<ol>')
        elif level < prev_level:
            # Close list(s) and their parent <li> for each step up
            for _ in range(prev_level - level):
                lines.append('</li>')
                lines.append('</ol>')

        lines.append(f'<li><a href="#{anchor}">{label}</a>')
        prev_level = level

    # Close all open <li> and <ol> tags back to the root
    for _ in range(prev_level - headings[0][0]):
        lines.append('</li>')
        lines.append('</ol>')

    lines.append('</li>')   # close final item
    lines.append('</ol>')
    lines.append('</nav>')
    return '\n'.join(lines)


def process_toc(content):
    """Replace <toc /> with a generated table of contents and add anchors to headings.

    Steps:
      1. Scan content for h1–h6 tags to collect (level, text) pairs.
      2. Assign each heading a unique anchor id (Wikipedia-style slug,
         disambiguated with _2, _3, … suffixes for duplicates).
      3. Rewrite each heading tag to include id="<anchor>".
      4. Build the nested TOC HTML.
      5. Replace the <toc /> placeholder with the built TOC.
    """
    if not _TOC_TAG_RE.search(content):
        return content  # nothing to do

    # --- Pass 1: collect headings and assign anchors ---
    seen = {}      # slug -> count of times seen so far
    headings = []  # (level, anchor, inner_html)

    def _record_heading(m):
        level = int(m.group(2))
        inner = m.group(4)
        base_slug = _slugify(inner)
        if not base_slug:
            base_slug = f'section'
        count = seen.get(base_slug, 0) + 1
        seen[base_slug] = count
        anchor = base_slug if count == 1 else f'{base_slug}_{count}'
        headings.append((level, anchor, inner))
        return m.group(0)  # unchanged for now; rewrite in pass 2

    _HEADING_RE.sub(_record_heading, content)

    # --- Pass 2: rewrite headings to inject id= attribute ---
    seen2 = {}

    def _inject_anchor(m):
        open_tag  = m.group(1)   # e.g. <h2 class="foo">
        level_str = m.group(2)   # e.g. 2
        attrs     = m.group(3)   # existing attributes (may be empty)
        inner     = m.group(4)
        close_tag = m.group(5)

        base_slug = _slugify(inner)
        if not base_slug:
            base_slug = 'section'
        count = seen2.get(base_slug, 0) + 1
        seen2[base_slug] = count
        anchor = base_slug if count == 1 else f'{base_slug}_{count}'

        # If the tag already carries an id, leave it alone.
        if re.search(r'\bid\s*=', attrs, re.IGNORECASE):
            return m.group(0)

        new_open = f'<h{level_str}{attrs} id="{anchor}">'
        return f'{new_open}{inner}{close_tag}'

    content = _HEADING_RE.sub(_inject_anchor, content)

    # --- Build and insert the TOC ---
    toc_html = _build_toc(headings)
    content = _TOC_TAG_RE.sub(toc_html, content, count=1)

    return content


def _apply_flag_p(text):
    """Wrap plain-text paragraph blocks in <p>…</p>.

    A "paragraph block" is a run of one or more non-empty lines that:
      - does not start with a block-level HTML tag, and
      - is separated from adjacent blocks by at least one blank line.

    Lines that open (or close) a block-level element are emitted verbatim so
    that existing HTML structure is never disturbed.
    """
    # Split into chunks separated by blank lines, preserving the blank lines
    # themselves so we can reassemble faithfully.
    chunks = re.split(r'(\n{2,})', text)

    out = []
    for chunk in chunks:
        # Pass blank-line separators through unchanged.
        if re.fullmatch(r'\n+', chunk):
            out.append(chunk)
            continue

        # A chunk may contain multiple lines; check every line.
        lines = chunk.split('\n')

        # If *any* line in the chunk looks like a block tag, emit it as-is.
        if any(_BLOCK_TAG_RE.match(line) for line in lines):
            out.append(chunk)
            continue

        # Plain text block – skip if entirely empty/whitespace.
        stripped = chunk.strip()
        if not stripped:
            out.append(chunk)
            continue

        out.append(f'<p>{stripped}</p>')

    return ''.join(out)


def process_auto_markup(content):
    """Detect and process all <auto flags="…" /> tags in *content*.

    Each tag is consumed (removed from the output) and the flags it lists are
    applied to the entire content string in the order they appear in the flags
    attribute.  Currently defined flags:

        p – wrap paragraph-looking text blocks in <p>…</p>

    See also: process_toc(), which handles the separate <toc /> tag.
    """
    flags_found = set()

    def collect_flags(match):
        flags_found.update(match.group(1))  # each character is a flag
        return ''                            # remove the tag from content

    # Strip all <auto .../> tags and collect every flag mentioned.
    content = _AUTO_TAG_RE.sub(collect_flags, content)

    # Apply flags in a deterministic order (alphabetical).
    for flag in sorted(flags_found):
        if flag == 'p':
            content = _apply_flag_p(content)
        # Future flags go here.

    return content


def main(template_path, output_dir, no_warn=False, verbose=False, force_update=False):
    # Read the template file
    with open(template_path, 'r') as template_file:
        template_content = template_file.read()

    if verbose:
        print(f"{'-' * 80}\nBegin output\n{'-' * 80}")

    # Iterate through content files
    for subdir, _, files in os.walk(output_dir):
        for file in files:
            if file.endswith(".content"):
                content_file_path = os.path.join(subdir, file)

                # Extract date information from the filename
                _, year_str, month_str, _ = content_file_path.split(os.sep)
                file_base_name = os.path.splitext(os.path.basename(content_file_path))[0]

                # Read and process content
                with open(content_file_path, 'r') as content_file:
                    raw_content = content_file.read()

                processed_content = process_toc(process_auto_markup(raw_content))

                # Inject into template
                result = template_content.replace(
                    '<div class="content"></div>',
                    f'<div class="content">{processed_content}</div>',
                )

                # Print date, hyphens, and result
                if verbose:
                    print(f"{year_str}-{month_str}-{file_base_name}\n{'-' * 80}\n{result}\n{'-' * 80}")

                # Create or warn about existing HTML file
                html_output_path = os.path.join(output_dir, f"{year_str}/{month_str}/{file_base_name}.html")
                file_exists = os.path.exists(html_output_path)
                if file_exists and no_warn == False:
                    print("\033[91mWarning: The file {} already exists.\033[0m".format(html_output_path), file=sys.stderr)
                if (not file_exists) or force_update:
                    try:
                        os.makedirs(os.path.dirname(html_output_path))
                    except OSError as e:
                        if e.errno != errno.EEXIST:
                            raise
                    with open(html_output_path, 'w') as html_file:
                        html_file.write(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Process content files with a template.")
    parser.add_argument("--template", default="template.html", help="Path to the template file")
    parser.add_argument("--output", default=".", help="Output directory")
    parser.add_argument("--force-update", action="store_true", help="Force update HTML files if they already exist")
    parser.add_argument("--verbose", action="store_true", help="Verbose output")
    parser.add_argument("--no-warn", action="store_true", help="Don't show warnings")
    args = parser.parse_args()

    template_path = args.template
    output_dir = args.output

    if not os.path.isfile(template_path):
        print(f"Error: Template file {template_path} not found.")
        sys.exit(1)

    if not os.path.isdir(output_dir):
        print(f"Error: Output directory {output_dir} not found.")
        sys.exit(1)

    main(template_path, output_dir, no_warn=args.no_warn, verbose=args.verbose, force_update=args.force_update)

    rebuild_indexes.main()