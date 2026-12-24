# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Provide Django template tags and filters for rendering calculator pages.

from django import template
from django.templatetags.static import static

from qcore import qhtml, UnitRegistry, QtyRegistry, qjson_dumps, qpretty_json
from qutil import href_url, is_debug, user_name, user_process, hx_target, fid2owner
from django.utils.safestring import mark_safe
from qutil import page_link, iif, qaddr, cal_link, calurl, encode_url_param, step2_attrs
from qvars import qc_gpref as gs
from qsite import STATIC_VERSION
from django.utils.html import format_html
from django.conf import settings
from django.contrib.staticfiles import finders
from calc import QCals, StdJson, get_html, ancestors, QPref, QInput, cur_loader
import qconst
import re

register = template.Library()


# | start of lineless ------------------
class LinelessNodeX(template.Node):
    # remove all blank lines excluding that within textarea, pre
    # `LinelessNodeX` cost is only about 0.1% of a typical page median request time
    def __init__(self, nodelist):
        self.nodelist = nodelist

    def render(self, context):
        output = self.nodelist.render(context)

        # List of tags to preserve blank lines inside, e.g., textarea for CodeMirror
        preserve_tags = ['textarea', 'pre']

        def preserve_blank_lines(match):
            # Capture the full tag including its content
            full_match = match.group(0)
            return full_match  # Return the match unchanged

        # Regex to match any content inside specified tags
        pattern = r'(<({})[^>]*>[\s\S]*?</\2>)'.format('|'.join(preserve_tags))

        # Store matched content to avoid modifying it
        markers = {}
        output_copy = output  # Copy the output to work on

        # Replace the matched content with markers
        for i, match in enumerate(re.finditer(pattern, output)):
            marker = f"__MARKER_{i}__"
            markers[marker] = preserve_blank_lines(match)
            output_copy = output_copy.replace(match.group(0), marker, 1)

        # Remove blank lines from the rest of the content (outside preserved tags)
        output_copy = re.sub(r'\n\s*\n+', '\n', output_copy)

        # Restore the original content inside the preserved tags
        for marker, original_content in markers.items():
            output_copy = output_copy.replace(marker, original_content)

        return output_copy


class LinelessNode(template.Node):
    # remove all blank lines including within textarea, pre
    def __init__(self, nodelist):
        self.nodelist = nodelist

    def render(self, context):
        content = self.nodelist.render(context)
        # Use regex to remove empty lines
        content = re.sub(r'\n\s*\n', '\n', content)
        return content


@register.tag
def lineless(parser, token):
    """Removes all empty lines in the content - quicker"""
    nodelist = parser.parse(('endlineless',))
    parser.delete_first_token()
    return LinelessNode(nodelist)


@register.tag
def lineless_ex(parser, token):
    """Removes empty lines in the content excluding textarea and pre -- slower"""
    nodelist = parser.parse(('endlineless_ex',))
    parser.delete_first_token()
    return LinelessNodeX(nodelist)


# | end of lineless ------------------


@register.filter
def field_root(value):
    """
    Return the root field name.

    x                 -> x
    x_uom             -> x
    x_part            -> x
    x_part_uom        -> x

    x_1_part          -> x
    x_1_part_uom      -> x
    x_2_part          -> x
    x_2_part_uom      -> x
    """
    if not value:
        return value
    if qconst.DICT_KEY_SEP in value:  # qdict x--A -> x
        return value.split(qconst.DICT_KEY_SEP)[0]
    if re.search(qconst.TOK_LIST_INDEX_PATTERN, value):  # qlist x_1 -> x
        return value.rsplit(qconst.TOK_INDEX_SEP, 1)[0]
    return qconst.FIELD_ROOT_SUFFIX_PATTERN.sub('', value)


@register.simple_tag
def setting(name):
    return getattr(settings, name)


@register.simple_tag
def site_addr():
    return qaddr()


@register.simple_tag
def replace(value, old_string, new_string):
    return value.replace(old_string, new_string)


@register.simple_tag
def access_by_key(value, arg_key):
    return value.get(arg_key, None)


@register.simple_tag
def get_fav_state(func_id, fav_dict):
    var_input_list = fav_dict.get(func_id, None)
    if var_input_list:
        return 0 in var_input_list
    return False


@register.simple_tag
def is_in(value, list_or_dict):
    """Check if value is in list_or_dict."""
    return value in list_or_dict


@register.filter
def jdumps(dict_):
    return qjson_dumps(dict_)


@register.simple_tag
def step2_out(entries):
    """Step2 entries for the post-Calculate row: those that read the result and have no insert slot."""
    return [e for e in (entries or []) if not e.get('place') and e.get('source') != 'input']


@register.simple_tag
def step2_hx(entry, cid):
    return mark_safe(step2_attrs(entry, cid))


@register.simple_tag
def pretty_io(request, cid, name):
    json_data = {
        cid: {
            "function": name,
            "input": request.json_d4f,
            "output": request.ojson_d4f,
            "status": request.output_form.doc,
            "times": request.times,
        }
    }
    prj = qpretty_json(json_data)
    html_output = prj.replace('\n', '<br>').replace(' ', ' ')
    return mark_safe(html_output)


@register.simple_tag
def isdebug():
    return is_debug()


@register.simple_tag
def uinfo(request=None):
    return user_name(request)


@register.simple_tag
def upinfo():
    return user_process()


@register.filter
def ucal_name(func_id):
    return func_id.split('-')[0]


@register.simple_tag
def cur_asof():
    return cur_loader.cur_as_of()


@register.filter
def readonly_form(form):
    for field in form.fields.values():
        field.widget.attrs['readonly'] = 'readonly'
    return form


@register.filter
def hashelp(page):
    return page in ['cal', 'console']


@register.simple_tag
def tprint(v):  # for debugging
    print(v)


@register.simple_tag
def ctf(cond, tv, fv):
    return iif(cond, tv, fv)


@register.simple_tag
def cal_var_url(calc_id, input_id: int, encode=True, run=True, shareable_only=True, is_public=True, core=False):
    execute = '&action=calculate' if run else ''
    calc_core = 'calc/core' if core else 'calc'
    calc_id, cal_name, calc_owner = fid2owner(calc_id)

    var_info = QInput.get_var_info(input_id)
    var_owner = var_info.user.username if var_info else ''
    variant = var_info.variant_id if var_info else 0
    token = var_info.access_token if var_info else ''
    is_example = var_info and var_info.is_example

    # if var_owner == qvars.app_user.username and variant > 0:  # | example - shareable
    if is_example and variant > 0 and is_public:  # | example - shareable
        # return f'{qaddr()}/calc/{calc_id}/' + encode_url_param(f"?variant={variant}{execute}", encode)
        return f'{qaddr()}/{calc_core}/{calc_id}/' + encode_url_param(f"?example={variant}{execute}", encode)
    elif token:  # | token - shareable
        return f'{qaddr()}/{calc_core}/{calc_id}/' + encode_url_param(f"?token={token}{execute}", encode)
    # elif var_owner != qvars.app_user.username and variant > 0 and not shareable_only: # | private - not shareable
    elif not is_example and variant > 0 and not shareable_only:  # | private - not shareable
        return f'{qaddr()}/{calc_core}/{calc_id}/' + encode_url_param(
            f"?variant={variant}&var_owner={var_owner}{execute}", encode)
    elif not calc_owner or not shareable_only or is_public:  # | standard, shareable or user, not shareable
        execute = '?action=calculate' if run else ''
        return f"{qaddr()}/{calc_core}/{calc_id}/{execute}"
    else:
        return None


@register.simple_tag
def cal_var_desc(func_id: str, input_id: int):
    cal_id, cal_name, cal_owner = fid2owner(func_id)
    var_info = QInput.get_var_info(input_id)
    var_owner = var_info.user.username if var_info else ''
    variant = var_info.variant_id if var_info else 0
    token = var_info.access_token if var_info else ''

    remark = f'Calculator: {cal_id}, '
    cal_owner = cal_owner or 'qcalc'
    remark += f'Created by: {cal_owner}, '

    # # if var_owner == qvars.app_user.username and variant > 0:
    # if var.is_example and variant > 0:
    #     remark += f'E#{variant}: {var.description if var else ''}, Variant owner: {var_owner}, '
    # # elif var_owner != qvars.app_user.username and variant > 0:
    # elif variant > 0:
    #     remark += f'V#{variant}: {var.description if var else ''}, Variant owner: {var_owner}, '
    remark += f'V#{variant}: {var_info.description if var_info else ''}, Variant owner: {var_owner}, '

    if token:
        remark += f'Access Token: {token}, '

    return remark


@register.filter
def home_url(url_part):
    return qaddr() + url_part


@register.simple_tag
def concat(*args):
    """Concatenates all arguments into a single string."""
    return ''.join(map(str, args))


@register.simple_tag
def parents(name, page_type):
    return ancestors(name, page_type)


@register.simple_tag
def add_head(title: str, desc: str, name: str = '',
             imagelist: list | None = None, csslist: list | None = None, categories: list | None = None):
    head = get_html(title, desc, name, imagelist, csslist, categories)
    return mark_safe(head)


@register.simple_tag
def static_ver(path):
    # outside DEBUG serve the .min file made by setup/run_minify.bat, when it exists
    if not settings.DEBUG and not path.endswith('.min.js') and not path.endswith('.min.css'):
        min_path = re.sub(r'\.(js|css)$', r'.min.\1', path)
        if min_path != path and finders.find(min_path):
            path = min_path
    full_url = static(path)
    return format_html('{}?v={}', full_url, STATIC_VERSION)


def _current_theme():
    theme = QPref.getp1('theme', 'auto')
    valid_themes = StdJson.themes.get('choices', []) if isinstance(StdJson.themes, dict) else []
    if (valid_themes and theme not in valid_themes) or not re.fullmatch(r'[a-z0-9_-]+', str(theme)):
        theme = 'auto'
    return theme


@register.simple_tag
def theme_name():
    # value of <html data-theme="...">; css/qcalc.css switches all colours on it
    return _current_theme()


@register.simple_tag
def calc_cols():
    # CSS variable value; 100 effectively means no cap
    return int(QPref.getp1('calc_per_row', 2) or 2) or 100


@register.simple_tag
def get_text(key):
    return StdJson.texts.get(key, '')


@register.filter
def deslash(uname_xpr, conv=0):
    # deslash with optional converted units
    # used in from_unit and to_units with conv() and conv2()
    def replace_slash(x):
        return x.replace('/', '!')

    if uname_xpr is None:
        return uname_xpr

    if conv == 0:
        return replace_slash(uname_xpr)
    else:
        if uname_xpr in UnitRegistry.table:
            return replace_slash(UnitRegistry.table[uname_xpr].conv_name)
        if uname_xpr in QtyRegistry.info:
            return replace_slash(QtyRegistry.info[uname_xpr]['qty'].unit.conv_name)

        try:
            unit = UnitRegistry.find(uname_xpr)
            return replace_slash(unit.conv_name)
        except Exception:
            pass

        return replace_slash(uname_xpr)


@register.simple_tag
def render_help_text(field):
    tooltip_text = getattr(field, 'help_text', '') or ''
    # help_inline is set on the form field (BoundField.field), not on the BoundField
    inline_text = getattr(getattr(field, 'field', None), 'help_inline', '') or ''

    parts = []
    if tooltip_text:
        parts.append(format_html(
            (
                "<a class='qcalc-help-tip' tabindex='0' data-toggle='tooltip' "
                "data-trigger='hover focus' data-placement='top' title='{}'>"
                "<img src='{}' class='info' alt='Help'></a>"
            ),
            tooltip_text,
            static('calc/images/info.png'),
        ))
    if inline_text:
        parts.append(format_html(
            "<small class='text-muted d-block qcalc-help-inline'>{}</small>",
            inline_text,
        ))
    return mark_safe(''.join(parts))


@register.simple_tag
def target_swap_first():
    return mark_safe(hx_target('f'))


@register.simple_tag
def target_swap_last():
    return mark_safe(hx_target('l'))


@register.simple_tag
def callink(calname, caption, link_class='', icon_class='', target='f', parameters='', card=False):
    return mark_safe(cal_link(calurl(calname, parameters), caption, link_class, icon_class, target, card=card))


@register.simple_tag
def pagelink(pageurl, caption, link_class='', icon_class='', card=False):
    # {% pagelink '/page/about/' 'About Page' %}
    return mark_safe(page_link(pageurl, caption, link_class, icon_class, card=card))


@register.filter
def showlabel(field):
    return (qconst.TOK_UOM not in field.name and qconst.TOK_PART not in field.name
            and not field.is_hidden and field.label)


@register.filter
def noindex(sfunc):
    return sfunc not in QCals.qc_user_list


@register.simple_tag
def demo_mode(user):
    # check node.is_visible() to be consistent
    return gs['demo_mode'] and user.is_active


@register.filter
def is_visible(node, request):
    return node.is_visible(request)


@register.filter
def uleafcount(node, user):
    # check is_visible rules in mode_tree.py
    if settings.DEBUG:
        return node.leafcount  # - node.democount + \
        # iif(gs['demo_mode'], node.democount, 0)
    else:
        return node.leafcount - node.democount - node.admincount + \
            iif(gs['demo_mode'] and user.is_active, node.democount, 0) + \
            iif(user.is_staff, node.admincount, 0)


@register.filter
def href(addurl):
    return href_url(addurl)


@register.filter
def n1(counter, n: str) -> bool:
    return (counter - 1) % int(n) == 0


@register.filter
def n2(counter, n: str) -> bool:
    return counter % int(n) == 0


@register.filter
def endswith(string: str, suffix: str):
    return string.endswith(suffix)


@register.filter
def qtyval(fname, frm):  # weight_rq_uom
    # | used to determine value of qty to be used in conv() func link
    vfield = fname.replace(qconst.TOK_UOM, '')
    # | v = frm[vfield].value() if vfield in frm else None  # frm is not a dict
    try:
        v = frm[vfield].value()
        return v.replace(',', '')
    except:
        return '1'


@register.filter
def excluded(dict_):
    rdict = {}
    types = [qhtml]
    for k, v in dict_.items():
        # print(type(v))
        if type(v) not in types:
            rdict[k] = v
        else:
            rdict[k] = 'n/a'
    return rdict
