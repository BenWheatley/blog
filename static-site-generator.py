#!/usr/bin/python3
# -*- coding: utf-8 -*-

import os
import sys
import errno
import re
from collections import OrderedDict
from datetime import datetime
import argparse
import rebuild_indexes

# Block-level HTML tags that must never be wrapped in <p>.
# Includes all HTML5 semantic/structural block elements plus MathML root.
# Only container tags need listing here — once we detect an opening block tag
# we track depth, so inner tags (mrow, mfrac, mi, …) are never seen by the
# paragraph logic.
_BLOCK_TAGS = {
    'address', 'article', 'aside', 'blockquote', 'canvas', 'dd', 'details',
    'dialog', 'div', 'dl', 'dt', 'fieldset', 'figcaption', 'figure', 'footer',
    'form', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'header', 'hgroup', 'hr',
    'li', 'main', 'math', 'nav', 'noscript', 'ol', 'p', 'pre', 'script',
    'section', 'style', 'summary', 'table', 'tbody', 'td', 'tfoot', 'th',
    'thead', 'tr', 'ul',
}

# Opening block tag that does not also close on the same line.
_BLOCK_OPEN_RE = re.compile(
    r'^\s*<(' + '|'.join(_BLOCK_TAGS) + r')(?:\s[^>]*)?>(?!.*</\1\s*>)',
    re.IGNORECASE,
)
# Self-closing block tag, e.g. <hr />.
_BLOCK_SELF_CLOSE_RE = re.compile(
    r'^\s*<(' + '|'.join(_BLOCK_TAGS) + r')(?:\s[^>]*)?/>',
    re.IGNORECASE,
)
# Closing block tag.
_BLOCK_CLOSE_RE = re.compile(
    r'^\s*</(' + '|'.join(_BLOCK_TAGS) + r')\s*>',
    re.IGNORECASE,
)
# Block element that opens and closes on a single line.
_BLOCK_ONELINER_RE = re.compile(
    r'^\s*<(' + '|'.join(_BLOCK_TAGS) + r')(?:\s[^>]*)?>.*</\1\s*>',
    re.IGNORECASE,
)

# HTML comment boundaries.
_COMMENT_OPEN_RE  = re.compile(r'<!--')
_COMMENT_CLOSE_RE = re.compile(r'-->')

# Matches both self-closing and paired <citation> tags.
# Group 1: name when double-quoted; group 2: name when single-quoted.
# Group 3: body content (None if self-closing; possibly empty str if paired-empty).
# Retrieve name with: m.group(1) or m.group(2)
_CITATION_RE = re.compile(
    '<citation\\s+name=(?:"([^"]+)"|\'([^\']+)\')\\s*(?:/>()|>(.*?)</citation\\s*>)',
    re.IGNORECASE | re.DOTALL,
)

# Matches the <references /> tag.
_REFERENCES_RE = re.compile(r'<references\s*/>', re.IGNORECASE)


def _backlink_label(n):
    """Convert 0-based index to Wikipedia-style back-link label: 0→a, 1→b, 26→aa …"""
    label = ''
    n += 1
    while n > 0:
        n, r = divmod(n - 1, 26)
        label = chr(ord('a') + r) + label
    return label


def process_citations(content, source_path='<unknown>'):
    """Process <citation name="…">…</citation> and <references /> tags.

    Pass 1 – scan all citation tags in document order to assign reference
             numbers (first appearance of a name wins), collect body text,
             and validate consistency.  Errors:
               • a name has two different non-empty bodies   → fatal
               • a name has no non-empty body at all         → fatal
             Either condition prints to stderr and calls sys.exit(1), leaving
             any already-written output files untouched.

    Pass 2 – replace each inline citation tag with a numbered anchor link:
               <a id="cite-NAME-N" href="#ref-NAME">[NUMBER]</a>

    Pass 3 – replace <references /> with:
               <h2>References</h2>
               <ol>
                 <li id="ref-NAME">
                   <a href="#cite-NAME-1">[a]</a><a href="#cite-NAME-2">[b]</a>
                   <cite>…body…</cite>
                 </li>
                 …
               </ol>
    """
    has_references_tag = bool(_REFERENCES_RE.search(content))
    has_citation_tags   = bool(_CITATION_RE.search(content))

    if has_citation_tags and not has_references_tag:
        print(
            f"\033[91mError in {source_path}: <citation> tag(s) found but no "
            f"<references /> tag is present in the document.\033[0m",
            file=sys.stderr,
        )
        sys.exit(1)

    if not has_references_tag:
        return content

    # ── Pass 1: scan ──────────────────────────────────────────────────────────
    ref_order   = []               # names in first-appearance order
    ref_body    = {}               # name → body str, or None if not yet seen
    occurrences = OrderedDict()    # name → [] (anchor ids filled in pass 2)
    errors      = []

    for m in _CITATION_RE.finditer(content):
        name            = m.group(1) or m.group(2)
        is_self_closing = m.group(3) is not None  # sentinel group present = self-closing
        raw_body        = None if is_self_closing else m.group(4)
        body     = raw_body.strip() if raw_body is not None else None  # None = self-closing or empty

        if name not in occurrences:
            ref_order.append(name)
            occurrences[name] = []
            ref_body[name]    = None

        if body:  # non-empty defining tag
            if ref_body[name] is not None and ref_body[name] != body:
                errors.append(
                    f"Citation '{name}' defined with conflicting bodies:\n"
                    f"  existing : {ref_body[name]!r}\n"
                    f"  new      : {body!r}"
                )
            else:
                ref_body[name] = body

    for name in ref_order:
        if not ref_body.get(name):
            errors.append(
                f"Citation '{name}' is used but has no non-empty body defined."
            )

    if errors:
        for e in errors:
            print(f"\033[91mError in {source_path}: {e}\033[0m", file=sys.stderr)
        sys.exit(1)

    ref_num = {name: i + 1 for i, name in enumerate(ref_order)}

    # ── Pass 2: replace inline citation tags with numbered links ──────────────
    use_count = {}

    def replace_citation(m):
        name = m.group(1) or m.group(2)
        n    = use_count.get(name, 0) + 1
        use_count[name] = n
        anchor_id = f'cite-{name}-{n}'
        occurrences[name].append(anchor_id)
        num = ref_num[name]
        return f'<a id="{anchor_id}" href="#ref-{name}">[{num}]</a>'

    content = _CITATION_RE.sub(replace_citation, content)

    # ── Pass 3: replace <references /> with rendered list ─────────────────────
    items = []
    for name in ref_order:
        backlinks = ''.join(
            f'<a href="#{anchor}">[{_backlink_label(i)}]</a>'
            for i, anchor in enumerate(occurrences[name])
        )
        items.append(
            f'<li id="ref-{name}">{backlinks}<cite>{ref_body[name]}</cite></li>'
        )

    references_html = '<h2>References</h2>\n<ol>\n' + '\n'.join(items) + '\n</ol>'
    content = _REFERENCES_RE.sub(references_html, content, count=1)
    return content


# Matches a paired <footnote>…</footnote> tag (never self-closing).
_FOOTNOTE_RE = re.compile(
    r'<footnote\s*>(.*?)</footnote\s*>',
    re.IGNORECASE | re.DOTALL,
)

# Matches the <footnotes /> tag.
_FOOTNOTES_RE = re.compile(r'<footnotes\s*/>', re.IGNORECASE)


def process_footnotes(content, source_path='<unknown>'):
    """Process <footnote>…</footnote> and <footnotes /> tags.

    Unlike <citation>, footnotes are always paired (never self-closing), are
    numbered purely by document order, and are never de-duplicated or reused
    — each <footnote> tag is a one-off.

    Pass 1 – scan all <footnote> tags in document order to assign numbers and
             collect their raw body text.

    Pass 2 – replace each <footnote>…</footnote> with an inline back-link:
               <a href="#footnote-N"><sup>N</sup></a>

    Pass 3 – replace <footnotes /> with:
               <h2>Footnotes</h2>
               <ol>
                 <li>
                   <aside id="footnote-N">
                     <p>…body…
                     <a href="#footnote-ref-N">↩</a></p>
                   </aside>
                 </li>
                 …
               </ol>

    The <sup>N</sup> marker only appears in the inline back-link in the body
    text; it's omitted from the footnote list itself since the <ol> already
    provides the numbering there.

    Footnote bodies are run through the same paragraph-wrapping logic used by
    the <auto flags="p" /> feature, so multi-paragraph bodies get proper <p>
    tags and single-paragraph bodies (the common case) end up with one <p>
    wrapping the <sup> marker, the text, and the back-link together.

    If <footnote> tags are present without a <footnotes /> tag anywhere in the
    document, this is a fatal error (the inline markers would have nowhere to
    link to).
    """
    has_footnotes_tag  = bool(_FOOTNOTES_RE.search(content))
    has_footnote_tags   = bool(_FOOTNOTE_RE.search(content))

    if has_footnote_tags and not has_footnotes_tag:
        print(
            f"\033[91mError in {source_path}: <footnote> tag(s) found but no "
            f"<footnotes /> tag is present in the document.\033[0m",
            file=sys.stderr,
        )
        sys.exit(1)

    if not has_footnotes_tag:
        return content

    # ── Pass 1: scan and number ────────────────────────────────────────────
    bodies = [m.group(1) for m in _FOOTNOTE_RE.finditer(content)]

    # ── Pass 2: replace each <footnote> with its numbered inline back-link ─
    counter = {'n': 0}

    def replace_footnote(m):
        counter['n'] += 1
        n = counter['n']
        return f'<a id="footnote-ref-{n}" href="#footnote-{n}"><sup>{n}</sup></a>'

    content = _FOOTNOTE_RE.sub(replace_footnote, content)

    # ── Pass 3: build and insert the footnotes list ────────────────────────
    items = []
    for i, raw_body in enumerate(bodies, start=1):
        # Paragraph-wrap the body the same way <auto flags="p" /> would, so
        # the marker and back-link end up inside the resulting <p> alongside
        # the footnote text.
        backlink = f'<a href="#footnote-ref-{i}">\u21a9</a>'  # ↩
        body_with_backlink = f'{raw_body.strip()}\n{backlink}'
        wrapped_body = _apply_flag_p(body_with_backlink)

        items.append(
            f'<li>\n<aside id="footnote-{i}">\n{wrapped_body}\n</aside>\n</li>'
        )

    footnotes_html = '<h2>Footnotes</h2>\n<ol>\n' + '\n'.join(items) + '\n</ol>'
    content = _FOOTNOTES_RE.sub(footnotes_html, content, count=1)
    return content


# Matches an explicit draft marker. Draft documents are excluded from publication.
_DRAFT_TAG_RE = re.compile(r'<draft\s*/>', re.IGNORECASE)

# Matches a self-closing <auto .../> tag and captures the flags attribute value.
_AUTO_TAG_RE = re.compile(
    r'<auto\s+flags=["\']([^"\']*)["\'\s]*/?>',
    re.IGNORECASE,
)

# Matches a self-closing <toc /> tag with an optional ignore="h1,h2,..." attribute.
# Group 1 captures the comma-separated ignore list (or None if absent).
_TOC_TAG_RE = re.compile(
    r'<toc(?:\s+ignore=["\']([^"\']*)["\'])?\s*/>',
    re.IGNORECASE,
)

# Matches an h1–h6 opening tag, capturing level and any existing attributes.
_HEADING_RE = re.compile(
    r'(<h([1-6])([^>]*)>)(.*?)(</h[1-6]>)',
    re.IGNORECASE | re.DOTALL,
)


def _slugify(text):
    """Convert heading text to a URL-safe anchor id, Wikipedia-style."""
    text = re.sub(r'<[^>]+>', '', text)
    text = text.strip()
    text = re.sub(r'\s+', '_', text)
    text = re.sub(r'[^\w\-]', '', text)
    return text


def _build_toc(headings):
    """Build a nested <ol> TOC from a list of (level, anchor, text) tuples.

    Levels are re-normalised relative to the minimum level present so that the
    TOC always starts at depth 0.  This means that if h1 is excluded via the
    ignore attribute and the first heading in the list is h2, the TOC still
    opens with a flat <ol> rather than a spuriously indented one.
    """
    if not headings:
        return ''

    # Re-normalise: shift all levels down so the minimum becomes 1.
    min_level = min(level for level, _, _ in headings)
    headings = [(level - min_level + 1, anchor, text)
                for level, anchor, text in headings]

    lines = ['<nav id="toc">', '<ol>']
    prev_level = headings[0][0]

    for level, anchor, text in headings:
        label = re.sub(r'<[^>]+>', '', text).strip()
        if level > prev_level:
            for _ in range(level - prev_level):
                lines.append('<ol>')
        elif level < prev_level:
            for _ in range(prev_level - level):
                lines.append('</li>')
                lines.append('</ol>')
        lines.append(f'<li><a href="#{anchor}">{label}</a>')
        prev_level = level

    for _ in range(prev_level - headings[0][0]):
        lines.append('</li>')
        lines.append('</ol>')

    lines.append('</li>')
    lines.append('</ol>')
    lines.append('</nav>')
    return '\n'.join(lines)


def process_toc(content):
    """Replace <toc /> with a generated table of contents and add anchors to headings.

    Supports an optional ignore attribute listing heading levels to exclude from
    the TOC (anchors are still injected into those headings so deep-links work,
    they just don't appear as TOC entries).  Example:

        <toc ignore="h1" />
        <toc ignore="h1,h2" />
    """
    tag_match = _TOC_TAG_RE.search(content)
    if not tag_match:
        return content

    # Parse the ignore list: "h1,h2" -> {1, 2}
    ignore_str = tag_match.group(1) or ''
    ignored_levels = set()
    for token in ignore_str.split(','):
        token = token.strip().lower()
        m = re.fullmatch(r'h([1-6])', token)
        if m:
            ignored_levels.add(int(m.group(1)))

    seen = {}
    headings = []

    def _record_heading(m):
        level = int(m.group(2))
        inner = m.group(4)
        base_slug = _slugify(inner) or 'section'
        count = seen.get(base_slug, 0) + 1
        seen[base_slug] = count
        anchor = base_slug if count == 1 else f'{base_slug}_{count}'
        # Only add to TOC if not in the ignore list.
        if level not in ignored_levels:
            headings.append((level, anchor, inner))
        return m.group(0)

    _HEADING_RE.sub(_record_heading, content)

    seen2 = {}

    def _inject_anchor(m):
        level_str = m.group(2)
        attrs     = m.group(3)
        inner     = m.group(4)
        close_tag = m.group(5)
        base_slug = _slugify(inner) or 'section'
        count = seen2.get(base_slug, 0) + 1
        seen2[base_slug] = count
        anchor = base_slug if count == 1 else f'{base_slug}_{count}'
        if re.search(r'\bid\s*=', attrs, re.IGNORECASE):
            return m.group(0)
        return f'<h{level_str}{attrs} id="{anchor}">{inner}{close_tag}'

    # Anchors are injected into ALL headings regardless of ignore list.
    content = _HEADING_RE.sub(_inject_anchor, content)
    toc_html = _build_toc(headings)
    content = _TOC_TAG_RE.sub(toc_html, content, count=1)
    return content


def _apply_flag_p(text):
    """Wrap plain-text paragraph blocks in <p>…</p>.

    Uses a stateful line-by-line pass that tracks three contexts:

      HTML comments (<!-- … -->)
        Passed through verbatim with no tag matching inside them, so block
        tags within comments never corrupt the block stack.

      Block-level elements (div, math, table, pre, …)
        Depth-tracked via a stack.  The entire multi-line element — including
        any blank lines inside it — is buffered and emitted as one opaque unit
        with no <p> wrapping.

      Plain text runs
        Accumulated into a paragraph candidate buffer and wrapped in <p>…</p>
        when a blank line (or EOF) is reached, provided the first line is not
        itself a block-level tag.
    """
    lines = text.split('\n')
    out = []

    block_stack = []   # open block tag names (lowercased)
    block_buf   = []   # lines buffered inside a block element
    para_buf    = []   # lines buffered as a paragraph candidate
    in_comment  = False
    comment_buf = []   # lines buffered inside an HTML comment

    def flush_para():
        if not para_buf:
            return
        stripped = '\n'.join(para_buf).strip()
        if stripped:
            first_line = next((l for l in para_buf if l.strip()), '')
            if (_BLOCK_ONELINER_RE.match(first_line) or
                    _BLOCK_SELF_CLOSE_RE.match(first_line) or
                    _BLOCK_OPEN_RE.match(first_line) or
                    _BLOCK_CLOSE_RE.match(first_line)):
                out.append(stripped)
            else:
                out.append(f'<p>{stripped}</p>')
        else:
            out.append('\n'.join(para_buf))
        para_buf.clear()

    for line in lines:
        stripped_line = line.strip()

        # ── HTML comment pass-through ─────────────────────────────────────
        if in_comment:
            comment_buf.append(line)
            if _COMMENT_CLOSE_RE.search(line):
                in_comment = False
                chunk = '\n'.join(comment_buf)
                comment_buf.clear()
                if block_stack:
                    block_buf.append(chunk)
                else:
                    flush_para()
                    out.append(chunk)
            continue

        if _COMMENT_OPEN_RE.search(line):
            rest_of_line = line[_COMMENT_OPEN_RE.search(line).end():]
            if not _COMMENT_CLOSE_RE.search(rest_of_line):
                # Multi-line comment opens here.
                in_comment = True
                if block_stack:
                    block_buf.append(line)
                else:
                    flush_para()
                    comment_buf.append(line)
                continue
            # Single-line comment: treat line as opaque.
            if block_stack:
                block_buf.append(line)
            else:
                flush_para()
                out.append(line)
            continue

        # ── Inside a block element ────────────────────────────────────────
        if block_stack:
            block_buf.append(line)
            close_m = _BLOCK_CLOSE_RE.match(line)
            if close_m and close_m.group(1).lower() == block_stack[-1]:
                block_stack.pop()
            # Track nested same-tag openings (e.g. nested <div>).
            open_m = _BLOCK_OPEN_RE.match(line)
            if open_m and block_stack and open_m.group(1).lower() == block_stack[-1]:
                block_stack.append(open_m.group(1).lower())
            if not block_stack:
                flush_para()
                out.append('\n'.join(block_buf))
                block_buf.clear()
            continue

        # ── Outside any block element ─────────────────────────────────────

        # Complete block element on one line.
        if _BLOCK_ONELINER_RE.match(line) or _BLOCK_SELF_CLOSE_RE.match(line):
            flush_para()
            out.append(stripped_line)
            continue

        # Opening block tag that does not close on this line.
        open_m = _BLOCK_OPEN_RE.match(line)
        if open_m:
            flush_para()
            block_stack.append(open_m.group(1).lower())
            block_buf.append(line)
            continue

        # Bare closing block tag.
        if _BLOCK_CLOSE_RE.match(line):
            flush_para()
            out.append(stripped_line)
            continue

        # Blank line → end of paragraph candidate.
        if not stripped_line:
            flush_para()
            out.append('')
            continue

        # Ordinary text line.
        para_buf.append(line)

    # EOF — flush whatever remains.
    if comment_buf:
        out.append('\n'.join(comment_buf))
    if block_buf:
        out.append('\n'.join(block_buf))
    flush_para()

    return '\n'.join(out)


def process_auto_markup(content):
    """Detect and process all <auto flags="…" /> tags in *content*.

    Each tag is consumed (removed from the output) and the flags it lists are
    applied to the entire content string.  Currently defined flags:

        p – wrap paragraph-looking text blocks in <p>…</p>

    See also: process_toc(), which handles the separate <toc /> tag.
    """
    flags_found = set()

    def collect_flags(match):
        flags_found.update(match.group(1))
        return ''

    content = _AUTO_TAG_RE.sub(collect_flags, content)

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

    drafts = []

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

                # Draft documents are not processed or published. Remove any
                # previously generated HTML so the index rebuild cannot include it.
                if _DRAFT_TAG_RE.search(raw_content):
                    drafts.append(content_file_path)
                    html_output_path = os.path.join(
                        output_dir, year_str, month_str, f"{file_base_name}.html"
                    )
                    if os.path.isfile(html_output_path):
                        os.remove(html_output_path)
                    continue

                processed_content = raw_content
                processed_content = process_citations(processed_content, source_path=content_file_path)
                processed_content = process_footnotes(processed_content, source_path=content_file_path)
                processed_content = process_toc(processed_content)
                processed_content = process_auto_markup(processed_content)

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

    if drafts:
        print("Draft documents excluded from publication:")
        for path in drafts:
            print(f"  - {path}")

        print("The following operations were skipped for these documents:")
        print("  - Citation processing")
        print("  - Footnote processing")
        print("  - Table-of-contents generation")
        print("  - Automatic markup processing (<auto />)")
        print("  - HTML template injection")
        print("  - HTML file generation or updating")
        print("  - Publication in index.md and index.html")
        print("  - Publication in categories.md and categories.html")
        print("  - Publication in tags.md and tags.html")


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