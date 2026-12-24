# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Convert calculator identifiers and expressions between user-facing and Python formats.

from titlecase import titlecase
import math
import re
import os
import io
import keyword
import tokenize
import inspect
import fnmatch
import qconst
from qutil import css2strs

fid_separator = '-'  # | '.' doesn't work with select2 field, can't be '_' as need to identify parts

# | DSL words that look like NAME tokens right after a number but aren't units (e.g. "5 to ft")
_non_unit_words = {'to', 'as'}


def insert_implicit_multiply(expr):
    """
    Insert '*' between a number and an immediately following unit/name, e.g.
    '5kg' -> '5*kg', '3.5 m' -> '3.5*m'. Leaves scientific/complex/hex numeric
    literals (3e5, 3j, 0x1A), string contents, and DSL words (to/as/keywords) untouched.
    """
    if '\n' in expr:  # column-offset reconstruction below only supports a single line
        return expr

    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(expr).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return expr

    skip_types = {
        tokenize.ENCODING, tokenize.ENDMARKER, tokenize.NEWLINE,
        tokenize.NL, tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT,
    }

    out = []
    last_end = 0
    prev_type = None
    for tok_type, tok_str, start, end, _ in tokens:
        if tok_type in skip_types:
            continue
        gap = expr[last_end:start[1]]
        if (
            prev_type == tokenize.NUMBER
            and tok_type == tokenize.NAME
            and not keyword.iskeyword(tok_str)
            and tok_str not in _non_unit_words
        ):
            gap = gap + '*' if gap else '*'
        out.append(gap)
        out.append(tok_str)
        last_end = end[1]
        prev_type = tok_type
    out.append(expr[last_end:])
    return ''.join(out)


def names2fid(catalog_name, cal_name):
    return cal_name if catalog_name == 'all' else f'{cal_name}{fid_separator}{catalog_name}'


def fid2names(fid):
    """
    Example, ext catalog: gold-ext => catalog=ext, func_name=gold
    Example, all catalog: gold => catalog=all, func_name=gold
    Example, user catalog: gold-super => catalog=super, func_name=gold
    """
    names = fid.split(fid_separator)
    catalog_name = names[1] if len(names) > 1 else "all"
    func_name_ = names[0]
    return catalog_name, func_name_


def fid2owner(func_id):
    # | e.g. func_id = func-owner__info, cal_id = func-owner
    cal_id = func_id.split('__')[0]
    names = cal_id.split(fid_separator)
    owner = names[1] if len(names) > 1 else 'qcalc'  # qvars.super_user.username
    # print(func_id, owner, qvars.app_user, qvars.app_user.username)
    cal_name = names[0]
    return cal_id, cal_name, owner


def fid2help_file(func_id, qty=False):
    """
    Example, ext catalog: gold-ext => ext/gold_help.html, ext/g/gold_help.html
    Example, all catalog: gold => all/gold_help.html, all/g/gold_help.html
    Example, user catalog: gold-super => super/gold_help.html, super/g/gold_help.html
    """
    if not qty:
        catalog, func_name_ = fid2names(func_id)
    else:
        catalog = "qty"
        func_name_ = func_id

    help_path = func_name_
    if func_name_.startswith('demo_'):
        help_path = os.path.join('demo', func_name_)
    if catalog == 'all' and func_name_.startswith('page_'):
        catalog = 'page'

    help_file = os.path.join(catalog, f"{help_path}_help.html")
    help_file_opt = os.path.join(catalog, func_name_[0], f"{help_path}_help.html")
    return help_file, help_file_opt


def to_python_expr(qexpr):  # deb@13.08.23, @25.11.23
    """Convert user expression syntax to evaluable Python (before calculation).

    ``^`` -> ``**`` (power), ``^^`` -> ``^`` (xor), and implicit multiplication is inserted.
    """
    expr = qexpr.replace('^', '**')  # exponent
    expr = expr.replace('****', '^')  # xor
    return insert_implicit_multiply(expr)  # 5kg -> 5*kg


def to_user_expr(qexpr):
    """Convert Python expression syntax back to user syntax (before displaying)."""
    expr = qexpr.replace('****', '^^')  # xor
    return expr.replace('**', '^')  # exponent


def url_to_user_expr(qexpr):
    """Convert a value received from a URL path to user syntax.

    ``/`` is written as ``!`` in URL paths (can't use | as it is a binary operator).
    ``!=`` is kept intact. This is the only place where ``!`` is decoded.
    """
    return to_user_expr(re.sub(r'!(?!=)', '/', qexpr))


def preprocess_expression(qexpr, disp=False):
    """Convert an expression between calculator syntax and Python syntax.

    With the default ``disp=False``, convert calculator syntax for evaluation:
    ``^`` becomes ``**`` and implicit multiplication is added. With
    ``disp=True``, convert Python exponent syntax back for display. For new
    code, ``to_python_expr()`` is clearer for the default conversion.
    """
    return to_user_expr(qexpr) if disp else to_python_expr(qexpr)


def title_to_variable(title, data_type=''):
    """Turn a display label into a lowercase variable name.

    Spaces become underscores, so ``title_to_variable('Annual Cost')`` returns
    ``'annual_cost'``. ``data_type`` is appended unchanged when you need a
    suffix such as ``'_qty'``.
    """
    title = title.replace(': ', qconst.DICT_KEY_SEP).replace(' ', '_').lower()
    title = title + data_type
    return title


def doc_title(name):
    var = name.replace('_', ' ').replace('-', ' ').strip()
    var = titlecase(var).replace('Qcalc', 'qCalc')
    return var


# titlecase automatically considers some special words
# but not all special words, e.g. "per" ref: curx()
PROPER_WORDS: dict = {
    'per': 'per',
    'is': 'is',
    'of': 'of',
    'qcalc': 'qCalc',
    'kpi': 'KPI',
}


def css2proper_dict(css: str) -> dict:
    return {word.lower(): word for word in css2strs(css)} if css else {}


def variable_to_title(var, pdict: dict | None = None):
    """Turn a variable name into a readable display label.

    ``variable_to_title('annual_cost')`` returns ``'Annual Cost'``. Common
    abbreviations such as ``kpi`` receive suitable capitalization. Pass
    ``pdict`` to override or add wording, for example
    ``variable_to_title('ac_cost', {'ac': 'Air Conditioning'})``.
    """
    word_dict = PROPER_WORDS if pdict is None else {**PROPER_WORDS, **pdict}
    var = qconst.TOK_RESULT_SUFFIX_PATTERN.sub('', var).replace('_', ' ').replace(qconst.DICT_KEY_SEP, ': ')
    words = [str(word_dict.get(word.lower(), word)) for word in titlecase(var).split()]
    return ' '.join(words)


def vlist2titles(func) -> list:
    # generate a dict with variable title and name from a variable list
    # can be used during returning a list of variables to be output
    titles = []
    params = list(inspect.signature(func).parameters.values())
    for p in params:
        titles.append(variable_to_title(p.name))
    return titles


def path_title(path):
    return path_to_title(path, qconst.name_separator, qconst.separator_display)


def path_to_title(path, separator='/', sep_display=' > '):
    path = path.replace('_', ' ').replace(separator, sep_display)
    path = titlecase(path)
    return path


def specified_args(func_or_args, spec, empty_spec='*'):
    """Choose calculator arguments by name, position, range, or pattern.

    ``func_or_args`` can be a function, a comma-separated string, or a list or
    tuple of argument names. In ``spec`` you can use:
    - ``'*'`` for every argument;
    - names or one-based positions such as ``'cost,3'``;
    - wildcards such as ``'*cost*'``;
    - ranges such as ``'2-5'`` or ``'price-total'``;
    - ``'~name'`` to exclude matching arguments.

    A number from 0 to 1 selects that fraction of the arguments. Empty input
    selects all arguments by default; use ``empty_spec=''`` to select none.
    The result is a list of selected names with duplicates removed.
    """
    if isinstance(func_or_args, str):
        all_args = css2strs(func_or_args)
    elif isinstance(func_or_args, (list, tuple)):
        all_args = list(func_or_args)
    else:
        all_args = inspect.getfullargspec(func_or_args).args

    if empty_spec not in ['*', '']:
        raise ValueError("empty_spec must be '*' or ''")

    # Default mode keeps legacy behavior for end-user selectors.
    # Strict mode prevents accidental expansion in layout metadata flows.
    empty_result = list(all_args) if empty_spec == '*' else []

    if spec is None:
        return empty_result

    if isinstance(spec, str):
        if spec.strip() == '':
            return empty_result
        spec = css2strs(spec)  # '*'-> ['*'], '1,2,3'->['1'],['2'],['3']

    if isinstance(spec, (list, tuple)) and len(spec) == 0:
        return empty_result

    if isinstance(spec, (list, tuple)) and "*" in spec:
        return list(all_args)

    n = len(all_args)

    if isinstance(spec, (int, float)):
        if 0 <= spec <= 1:
            return all_args[:math.ceil(n * spec)]
        raise ValueError("Numeric spec must be between 0 and 1")

    selected = []
    excluded = set()
    has_positive_token = False

    def squeeze_colon(text):
        """Remove spaces around ':' (e.g. 'Sales : Q1' -> 'Sales:Q1')."""
        return ':'.join(part.strip() for part in text.split(':')) if ':' in text else text

    all_args_norm = [squeeze_colon(a) for a in all_args]
    all_args_lower = [a.lower() for a in all_args_norm]
    all_args_t2v = [title_to_variable(variable_to_title(a)) for a in all_args_norm]

    def find_arg_index(name):
        name = squeeze_colon(name)
        if name in all_args_norm:
            return all_args_norm.index(name)

        name_lower = name.lower()
        if name_lower in all_args_lower:
            return all_args_lower.index(name_lower)

        t2v = title_to_variable(variable_to_title(name))
        if t2v in all_args_t2v:
            return all_args_t2v.index(t2v)

        return -1

    def resolve_token(tok):
        """Return 0-based index for an integer string or argument name, or None."""
        if isinstance(tok, int):
            return tok - 1
        if tok.isdigit():
            return int(tok) - 1
        idx = find_arg_index(tok)
        if idx != -1:
            return idx
        return None

    def indexes(item):
        """Return zero-based indexes represented by item."""
        if isinstance(item, int):
            return [item - 1]

        item = squeeze_colon(item)

        if item.isdigit():
            return [int(item) - 1]

        idx = find_arg_index(item)
        if idx != -1:
            return [idx]

        if "*" in item:
            item_lower = item.lower()
            matches = []
            for i, arg in enumerate(all_args_norm):
                cands = {
                    arg.lower(),
                    all_args_lower[i],
                    all_args_t2v[i].lower(),
                    variable_to_title(arg).lower(),
                }
                if any(fnmatch.fnmatch(cand, item_lower) for cand in cands):
                    matches.append(i)
            if matches:
                return matches

        if "-" in item:
            dash_indices = [i for i, char in enumerate(item) if char == "-"]
            for idx_dash in dash_indices:
                left_str = item[:idx_dash]
                right_str = item[idx_dash + 1:]
                left_idx = resolve_token(left_str)
                right_idx = resolve_token(right_str)
                if left_idx is not None and right_idx is not None:
                    step = 1 if left_idx <= right_idx else -1
                    return list(range(left_idx, right_idx + step, step))

        # | raise ValueError(f"Invalid argument specification: {item!r}")
        return []

    for item in spec:
        if not isinstance(item, str):
            # | raise TypeError(f"Invalid spec item: {item!r}")
            continue

        if item.startswith("~"):
            excluded.update(indexes(item[1:]))
        else:
            has_positive_token = True
            selected.extend(indexes(item))

    # | If there were no positive selectors (e.g. exclusions-only or empty spec),
    # | start from all arguments. Unknown-only positive selectors stay empty.
    if not selected and not has_positive_token:
        selected = list(range(n))

    # | Remove exclusions, preserve order, remove duplicates.
    result = []
    seen = set()

    for i in selected:
        if 0 <= i < n and i not in excluded and i not in seen:
            result.append(all_args[i])
            seen.add(i)

    return result


def unspecified_args(func_or_args, spec): # not used
    if isinstance(func_or_args, str):
        all_args = css2strs(func_or_args)
    elif isinstance(func_or_args, (list, tuple)):
        all_args = list(func_or_args)
    else:
        all_args = inspect.getfullargspec(func_or_args).args

    if spec is None:
        return []

    specified = specified_args(func_or_args, spec)

    specified_set = set(specified)
    return [arg for arg in all_args if arg not in specified_set]
