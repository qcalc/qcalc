# Calculator `__info()` Metadata Guide

<!-- TOC -->
* [Calculator `__info()` Metadata Guide](#calculator-__info-metadata-guide)
  * [1. Quick Reference](#1-quick-reference)
    * [1.1 Info Keys](#11-info-keys)
    * [1.2 Schema Keys](#12-schema-keys)
  * [2. A Complete Example](#2-a-complete-example)
  * [3. Core Presentation Info Keys](#3-core-presentation-info-keys)
    * [3.1 Info Key: `title`, `desc`, and `calculate`](#31-info-key-title-desc-and-calculate)
    * [3.2 Info Key: `images`](#32-info-key-images)
    * [3.3 Info Key: `schema`: Input Widgets and Field Options](#33-info-key-schema-input-widgets-and-field-options)
      * [3.3.1 Info Key: `choice`, `radio`, and `multiplechoice`](#331-info-key-choice-radio-and-multiplechoice)
      * [3.3.2 Searchable selects, tables, and lists](#332-searchable-selects-tables-and-lists)
    * [3.4 Info Key: `formula`](#34-info-key-formula)
  * [4. Input Interaction Patterns](#4-input-interaction-patterns)
    * [4.1 `autofill`: Fill fields from a selection](#41-autofill-fill-fields-from-a-selection)
    * [4.2 `related`: Dependent selections](#42-related-dependent-selections)
    * [4.3 `showhide`: Reveal inputs only when needed](#43-showhide-reveal-inputs-only-when-needed)
    * [4.4 `anyof`: Alternative ways to provide one value](#44-anyof-alternative-ways-to-provide-one-value)
    * [4.5 `reload`: Rebuild the form when a field changes](#45-reload-rebuild-the-form-when-a-field-changes)
      * [Which hooks do I need with `reload`?](#which-hooks-do-i-need-with-reload)
  * [5. Layout Keys](#5-layout-keys)
        * [5.1 Preferred dynamic layout keys](#51-preferred-dynamic-layout-keys)
        * [5.2 Simple split layout keys](#52-simple-split-layout-keys)
  * [6. Follow-up Actions and Discovery](#6-follow-up-actions-and-discovery)
    * [6.1 `step2`](#61-step2)
    * [6.2 `kins` and `tags`](#62-kins-and-tags)
    * [6.3 `xpr`, `url`, and `loop`](#63-xpr-url-and-loop)
  * [7. Advanced Trusted Markup and JavaScript](#7-advanced-trusted-markup-and-javascript)
    * [7.1 `script`](#71-script)
    * [7.2 `onsubmit`](#72-onsubmit)
    * [7.3 `inserts`](#73-inserts)
    * [7.4 `template`](#74-template)
  * [8. Parameterized Metadata](#8-parameterized-metadata)
  * [9. DotDict Notation](#9-dotdict-notation)
  * [10. Author Checklist](#10-author-checklist)
<!-- TOC -->

Every qCalc calculator is a Python function with a companion metadata function named `<calculator_name>__info()`. When this function exists, qCalc considers the corresponding function (without `__info` in name) as a **calculator**.

The metadata function suffix has a double underscore followed by `info` i.e. `__info()`. The function name may or may not have underscores in it e.g. `wall_paint()` or `bmi()`, but it is recommended not to use double underscore other than metadata function.

Metadata function `__info()` returns a dictionary that controls the calculator's title, instructions, inputs, layout, and optional follow-up actions.
If it raises an exception or returns something other than a dictionary, qCalc logs and surfaces the error rather than
silently ignoring it. When it returns a dictionary, `qfunc_info.json` values are merged over the returned metadata.

```python
# metadata function of the calculator named 'wall_paint'
def wall_paint__info(): 
    return {'title': 'Paint Required for a Wall'}

# calculator function named 'wall_paint'
def wall_paint(width='12 ft', height='8 ft', coats=2):
    # calculations ...
    return {'Paint needed': gallons, 'Tins to buy': tins}
```

An empty dictionary is valid, but a title is strongly recommended:

```python
def wall_paint__info():
    return {}
```

qCalc provides defaults for omitted keys. Start with `title`, `desc`, and, when needed, `schema`; add the other keys only when they make the calculator easier to use.

## 1. Quick Reference

Following table lists down the optional elements or info keys of a metadata function:

### 1.1 Info Keys
| Key | Type | Purpose |
|---|---|---|
| `title` | string | Calculator title shown to the user. |
| `desc` | string | Short explanation shown above the inputs. |
| `calculate` | string | Caption for the calculation button. |
| `schema` | dict | Per-input widget, choices, initial value, labels, and validation options. |
| `out_schema` | dict | Per-result display options of output tables: `col_widths`, `align`, `page_all`, see [create-calculators-examples](create-calculators-examples.md). |
| `autofill` | dict | Fill several inputs after a user chooses one value. |
| `related` | dict | Build dependent selection lists, such as country -> state -> city. |
| `showhide` | dict | Show or hide inputs when another input changes. |
| `anyof` | dict | Keep only one value in each group of alternative inputs. |
| `reload` | dict | Rebuild the form when an input changes and reset the listed inputs, see [4.5](#45-reload-rebuild-the-form-when-a-field-changes). |
| `images` | dict | Place images around the calculator. |
| `layout` | string | Overall page direction: lr or tb. |
| `inp1` | list or string | Simple split-input selector for section 1. |
| `out1` | list or string | Simple split-output selector for section 1. |
| `input_columns` | integer | Dynamic layout input column count (1 or 2). |
| `output_columns` | integer | Dynamic layout output column count (1 or 2). |
| `input_blocks` | list | Dynamic input block and tab layout spec. |
| `output_blocks` | list | Dynamic output block and tab layout spec. |
| `row` | list | Legacy key. Put named inputs on the same row. |
| `col` | list or integer | Legacy key. Start input columns. |
| `outcol` | list or string | Legacy key. Secondary output column selector. |
| `step2` | list | Offer a follow-up calculator or action after a successful result. |
| `kins` | comma-separated string | Related calculators displayed in the Related section. |
| `tags` | comma-separated string | Search and catalog tags. |
| `folder` | string | My Catalog folder of a calculator you create, as a dotted path such as `'projects.steel'` (`/` also works). Up to 4 levels; letters, digits, spaces and `_` only. Empty keeps it at the root. Ignored for library calculators, whose folder is their directory. |
| `xpr` | bool | Show or hide expression actions. Defaults to `True`. |
| `url` | bool | Show or hide the generated Browse link. Defaults to `True`. |
| `loop` | bool | Show or hide the Redo action. Defaults to `True`. |
| `script` | string | Trusted JavaScript used by client-side metadata features. |
| `onsubmit` | string | Trusted JavaScript run when the form is submitted. |
| `inserts` | dict | Trusted HTML placed at named points in the calculator template. |
| `remember` | bool | Set `False` to not save the last input values of this calculator. Defaults to `True`. |
| `recall` | bool | Set `False` to not recall the remembered input values when the calculator opens, the function defaults are used. Defaults to `True`. |
| `template` | string | Advanced template override. |

Key names are case-sensitive.

### 1.2 Schema Keys

The info key `schema` can be used to define the behavior of individual fields using 
various schema keys. Some examples are given below:

| Key       | Type | Purpose                                                      |
|-----------|---|--------------------------------------------------------------|
| `type`    | string | Type of a parameter e.g. `choice`, `radio`, `checkbox`, etc. |
| `choices` | string | list of choices if the parameter type is `choice`            |
| `initial` | string | default or initial value                                     |
| `formula` | string or dict | Calculate a field from other input fields while the form is built. |

> For further details about the field types and schema keys please see 
[qCalc field types](related-topics/qcalc-field-types.md)

## 2. A Complete Example

```python
# following line is required for back-end calculator creation
# from qcore import Qty

# Complete example, you can copy/paste to create in front end
def wall_paint__info():
    return {
        'title': 'Paint Required for a Wall',
        'desc': 'Enter the wall size and paint coverage. The estimate includes every coat.',
        'calculate': 'Estimate',
        'schema': {
            'coats': {
                'type': 'choice',
                'choices': {1: 'One coat', 2: 'Two coats'},
            },
        },
    }


def wall_paint(width='12 ft', height='8 ft', coverage='350 sqft/gal',
               tin_size='1 gal', coats=2):
    
    width_q = Qty(width, 'ft')
    height_q = Qty(height, 'ft')
    coverage_q = Qty(coverage, 'sqft/gal')
    tin_size_q = Qty(tin_size, 'gal')

    area = width_q * height_q * int(coats)
    paint = area / coverage_q
    tins = paint / tin_size_q

    return {'Paint needed': Qty(paint, 'gal'), 'Tins to buy': tins}

```
* This calculator uses the info keys: `title`, `desc`, `calculate`, and `schema`.
* The schema for the `coats` parameter uses the keys `type` and `choices`.
* Input names, such as `coats`, in the metadata must match the corresponding function parameter names, such as `coats`.
* Choices can be specified as a dictionary of `{value: description, ...}`: `'choices': {1: 'One coat', 2: 'Two coats'}`.
* Choices can also be specified simply as a list of values: `'choices': [1, 2]`.


## 3. Core Presentation Info Keys

### 3.1 Info Key: `title`, `desc`, and `calculate`

`title` is the visible calculator name. Use an action-oriented, plain-language title:

```python
'title': 'Paint Required for a Wall'
```

`desc` appears above the form. Explain the calculation, assumptions, or a material limitation in one short paragraph:

```python
'desc': 'Enter the wall size and paint coverage. The estimate includes every coat.'
```

The default button label is `Calculate`. Change it only when a short verb (one word if possible) better fits the task:

```python
'calculate': 'Estimate'
```

Following are some examples of labels of `Calculate` button: 
`Aggregate, Calculate, Compute, Convert, Display, Estimate, Explain, Load, Open, Process, Recommend, Resize, Rotate, Save, Send, Share, Show, Solve, Upscale`, etc.

### 3.2 Info Key: `images`

`images` places one or more images at the top, bottom, left, or right of the calculator. Paths should normally be relative to calculator static files.

```python
'images': {
    'top': ['calculators/ext/circle.line.jpg', '<another top image>'],
    'bottom': ['<bottom image path>']
}
```

Each position accepts a list of images (e.g. you can have another image at the top section, enter it separated by comma). Use images that clarify the task, such as a wall diagram for a paint calculator.
Avoid unnecessary use of image as it may slow down the performance of your calculator.

**Dark theme.** Images are shown in a soft frame and slightly dimmed so a white background does not glare. For black-on-white line art or diagrams (not photos or colour images), put `.line.` in the file name, e.g. `circle.line.jpg`. In the dark theme such an image is inverted so the lines turn light on the dark page; in the light theme it is unchanged.

### 3.3 Info Key: `schema`: Input Widgets and Field Options

Within the `schema`, you can specify the behavior of each parameter independently.

Without a schema, qCalc derives fields from function parameters, annotations, and default values. Use `schema` to clearly specify or customize a particular input.

```python
'schema': {
    'parameter_name': {
        'type': 'choice',
        'choices': {
            'stored_value': 'Text the user sees',
            'another_value': 'Another text',
        },
        'initial': 'stored_value',
        'label': 'Friendly field label',
        'help_text': 'Brief instruction for this input.',
        'required': True,
    },
}
```

Useful properties include `type`, `choices`, `initial`, `label`, `help_text`, `required`, `readonly`, disabled`, and `attrs`. qCalc also forwards ordinary Django-form properties such as validators and error messages where supported.

#### 3.3.1 Info Key: `choice`, `radio`, and `multiplechoice`

Use `choice`, `radio`, or `multiplechoice` for a known set of values. 
`choices` can be a list of `[values, ...]` or a dictionary of `{key:value, ...}` where key is the value passed to calculation; its value is the label shown to users.

```python
'schema': {
    'payment_frequency': {
        'type': 'radio',
        'choices': {'monthly': 'Monthly', 'yearly': 'Yearly'}, # as a dict
        'initial': 'monthly',
    },
    'services': {
        'type': 'checkboxselectmultiple',
        'choices': ['design', 'build', 'test'], # as a list of values
    },
}
```

#### 3.3.2 Searchable selects, tables, and lists

Use `qsel2` for searchable long lists:

```python
'schema': {
    'country': {
        'type': 'qsel2',
        'choices': ['Bangladesh', 'Japan', 'Canada', 'Germany', 'Australia'],
        'initial': 'Canada',
    },
}
```

For tables and repeated lists, use annotations `qtbl` and `qlist`.
user can resize these input controls during data entry. For tables, user can specify number of columns and rows.
For list user can add and remove rows.

```python
def material_cost__info():
    return {
        'title': 'Material Cost Schedule',
        'schema': {
            'items': {
                'initial': {
                    "columns": ["Item", "Quantity", "Unit Cost"],
                    "data": [
                        ["Brick", "3650 nos", "0.01 USD/nos"],
                        ["Sand", "100 cft", "3.5 USD/cft"],
                        ["Cement", "20 bag", "7.2 USD/bag"],
                    ]
                },
            },
        }
    }


def material_cost(items: qtbl):
    return items
```

* `qtbl` is the safer table annotation and accepts a plain `{'columns': ..., 'data': ...}` dictionary.
* Backend calculators can also use a full pandas DataFrame-compatible table with the `qtable` annotation.
* For frontend calculators, use `qtbl`, which is a lightweight version that mimics a pandas DataFrame.

### 3.4 Info Key: `formula`

Use the `formula` schema key for a calculated input field. qCalc evaluates the formula while building the form, so
the calculated value is available to the form and is passed to the calculator function. The schema field name must
also be a parameter of the calculator function.

For an expression formula, provide a Python expression as a string.

```python
def demo_formula_schema__info():
    return {
        'schema': {
            'subtotal': {
                'formula': 'mass1 + mass2',
                'type': 'qt',
                'attrs': {'readonly': True},
            },
        },
    }
```

For a callback formula, provide a dictionary with a `callback` and an explicit list of `depends`. The callback may
be named in the calculator catalog and receives a `HookContext`:

```python
def demo_formula_schema__info():
    return {
        'schema': {
            'total': {
                'formula': {
                    'callback': 'demo_formula_schema_total',
                    'depends': ['subtotal', 'packaging'],
                },
                'type': 'qt',
                'attrs': {'readonly': True},
            },
        },
    }


def demo_formula_schema_total(ctx):
    return ctx.current_value('subtotal') + ctx.current_value('packaging')
```

Use `ctx.current_value(name, type)` when the callback needs a particular converted type, for example
`ctx.current_value('subtotal', qt)`. A callback dependency list is required because qCalc cannot discover the fields
used inside a Python callback automatically.

Formula fields can depend on other formula fields. qCalc evaluates them in dependency order and rejects circular
dependencies. A formula field is normally read-only, so set `'attrs': {'readonly': True}` unless the user should be
able to replace the calculated value manually. If the formula depends on fields that trigger `reload`, qCalc adds the
formula field to the reload dependency chain automatically.

## 4. Input Interaction Patterns

### 4.1 `autofill`: Fill fields from a selection

Use `autofill` when a selected product, material, or preset supplies known values:

```python
'schema': {
    'brand': {
        'type': 'choice',
        'choices': ['standard', 'premium'],
        'initial': 'standard',
    },
},
'autofill': {
    'brand': { # autofill when brand is changed
        'fields': ['coverage', 'tin_size'], # autofill these fields
        'values': {
            'standard': ['350', '1'], # autofill with these values when brand is standard
            'premium': ['425', '1'], # values are in field order
        },
    },
},
```

* The `fields` order must match the value order in every `autofill` entry.
* You can fill in values of a quantity field.
* Sometimes it is better to make the those fields readonly which are automatically filled.

### 4.2 `related`: Dependent selections

Use `related` for country -> state -> city, department -> team -> employee, and similar chains.


```python
# Complete example, you can copy/paste to create in front end
def demo_related__info():
    return {
        'title': 'Demonstrating related metadata',
        'related': {
            'address': { # this is an arbitrary name of the group
                'fields': { # fields that are related
                    'country': 'Canada', # initial value of country
                    'province': 'Ontario', 
                    'city': 'Toronto',
                },
                'relation': { # how field values are related
                    'Canada': { # each country relates to provinces
                        'Ontario': ['Toronto', 'Ottawa'], # province relates to cities
                        'Quebec': ['Montreal', 'Quebec City'],
                    },

                    'USA': {'California': ['Los Angeles', 'San Diego']},
                },
            },
        },
    }


def demo_related(country, province, city):
    return f'Selection: {country}, {province}, {city}'
```
![demo_related calculator](../static/images/demo_related.jpg)
*Fig: How the 'demo_related' calculator looks inside qCalc*

* The current implementation supports up to four levels of dependency (e.g. country, state, city, zipcode). 
* Do not put the same field in both `related` and `anyof` or `showhide`; these features can compete for control of it.
* `related` data is fixed and updates in the browser. For choices that are computed on the server or depend on the request, see `__schema()` in [Calculator hooks](calculator-hooks.md#5-__schemactx).

### 4.3 `showhide`: Reveal inputs only when needed


```python
'showhide': {
    'rate_mode': { # field that determines other field's viibility
        'fields': ['custom_rate'], # list of fields to show/hide
        'callback': 'showCustomRate' # callback function name
    },
},
'script': '''
function showCustomRate(value) { # callback JavaScript function
    return [value === 'custom']; # value of rate_mode passed at runtime
}
''',
```
* Use `showhide` to keep some fields visible or hidden when necessary.
* For simple visibility rules, import a helper from `qutil` instead of writing JavaScript. Use `when_show` or `show_when` to build the `fields`/`callback` entry for one controlling field:
  * `when_show({value: fields})` when each value shows its own fields. It reads as "when mode is File, show upload":
    `'mode': when_show({'File': 'upload', 'URL': 'url', 'Text': 'text'})`
  * `show_when({field: values})` when fields are shared by several values. It reads as "show base when method is 1":
    `'method': show_when({'base': '1', 'side_a': ['2', '3'], 'angle': ['1', '2']})`
  * A tuple key in `when_show` (`('set', 'create'): 'api_key'`) or a list of values in `show_when` means "any of". `True`/`False` are the values of a checkbox. A value that is not listed hides all the fields.
* Use `show_fields({field: {controller: values}})` to list each field you want to show and what controls it. Unlike the other two helpers, `show_fields` returns the **entire `showhide` mapping**. Each target field must have exactly one controller, but different targets can use different controllers.

  ```python
  'showhide': show_fields({
      'provider': {'action': ['status', 'set', 'delete']},
      'api_key': {'action': 'set'},
      'custom_rate': {'rate_mode': 'custom'},
  }),
  ```

  Here, `action` set to `set` shows both `provider` and `api_key`. Selecting `status` or `delete` shows only `provider` of those two. The visibility of `custom_rate` depends only on `rate_mode`.
* For custom logic, define a JavaScript callback in `script`. The callback receives the controlling value and returns one Boolean for every field: `true` or `1` shows it; `false` or `0` hides it.
* For one simple javascript rule, qCalc also supports a compact callback such as `'callback': "@=='custom'"`. `@` will be replaced by selected value in runtime.
* Simple javascript rule snippet using multiple `@` is also possible, for example:
  * '@ >= 1 && @ <= 10'
  * '@ == 2 || @ == 3'
  * '@ != "" && @ != "none"'
  * '@ % 2 == 0 && @ > 0'
* Prefer a named callback function for anything more complex. 
* Use the special `__` key to hide a list of fields unconditionally:

```python
'showhide': {'__': {'fields': ['internal']}}
```

### 4.4 `anyof`: Alternative ways to provide one value

Suppose you want to calculate the area of a circle by providing either the radius or the diameter. You can use the `anyof` key to ensure that only one value is specified, which clears the other input.

```python
'anyof': {
    'circle_size': { # arbitrary group name
        'fields': ['radius', 'diameter'] # list of alternative fields
    },
}
```

* Use `anyof` when inputs are alternatives. When a user enters one value, qCalc clears the other fields in that group.
* `circle_size` here is an arbitrary group name. You may define several groups of fields.

### 4.5 `reload`: Rebuild the form when a field changes

Some fields decide what other fields offer. For example, the quantity of a unit converter decides which units can be 
selected. Add a `reload` entry for that field, with the list of fields that depend on it. Like `showhide`, `autofill` 
and `anyof`, `reload` is a key of the `__info()` dictionary, not of the `schema` entry:

```python
def conv2__info():
    return {
        'schema': {
            'quantity': {'type': 'choice', 'choices': UnitRegistry.categories(), 'initial': 'L'},
        },
        'reload': {
            'quantity': {'fields': ['from_unit', 'to_units']},  # fields that depend on the quantity
        },
    }
```

When the user changes `quantity`, qCalc rebuilds the input section on the server and runs `__input()` and 
`__schema()` again, so the new choices and default values can depend on the selected value 
(see [`__schema(ctx)`](calculator-hooks.md#5-__schemactx)).

* The listed fields are reset to their default values (the function defaults, or the values returned by `__input()`). 
Remembered values are not used for them.
* All other fields keep what the user has typed. This covers text, number, checkbox, choice, multiple select and 
select2 fields. Tables and file fields are not covered yet.
* A choice that is no longer offered by `__schema()` is dropped. If the current value of a `choice` or `radio` field 
is no longer offered, the first offered choice is selected (for example a mode that does not apply to the new quantity).
* Use an empty list, `{'fields': []}`, to rebuild the form without resetting any field.
* No url or `hx-*` attribute is needed, so it works for frontend calculators too.
* Use it on a plain `choice` field. A `qsel2` (select2) field does not reliably report a change.
* Do not put a field with a `reload` entry in `showhide` as well: the show/hide initialization fires a change event 
that would rebuild the form again and again.
* Inside a nested calculator (`qfunc`) write the field names as you do in the calculator itself, qCalc adds the 
prefix, as for `showhide`, `autofill` and `anyof`.
* On a quantity field (`qt`), the trigger is put on the value and the unit input, so changing either rebuilds the form. 
A quantity in the `fields` list stands for all its inputs, so list `'total'` to reset both the value and the unit of 
`total`. To show a computed, read-only quantity use `'attrs': {'readonly': True}`, see `demo_formula_qty` in 
`dem_hooks_basic.py`.
* `reload` needs a round trip to the server. For a small, fixed cascade that must update instantly in the 
browser use [`related`](#42-related-dependent-selections).

#### Which hooks do I need with `reload`?

None are required. `reload` only rebuilds the form and resets the listed fields. Add a hook only when the 
dependent fields must become something other than their normal defaults:

| Situation | Hook needed |
|---|---|
| The dependent fields only need their normal defaults again, or their static choices are fine for every value | None. They reset to the function defaults (and to the values of `__info()` or `qfunc_info.json`). |
| The choices of the dependent fields depend on the trigger field (units that depend on a quantity) | [`__schema(ctx)`](calculator-hooks.md#5-__schemactx). Without it the choices stay as in `__info()`. |
| The default selection of the dependent fields depends on the trigger field (a default unit that is valid for the quantity) | `__input(ctx)`. Without it they get the function defaults, which may not be among the new choices. |
| Both of the above | Both hooks. |

`__modify()` and `__command()` are never needed for `reload`.

In the hooks, read the value of the trigger field from `ctx`:
* The value the user has just selected is in `ctx.posted_raw('quantity')`, because the form is rebuilt by a post.
* On a first load it is the value the form starts with, `ctx.resolved_value('quantity')`: the function default, the
remembered value or the value in the calculator url.
* Use the posted value when there is one, else the resolved value, validate it and fall back to a default. 
`ctx.current_value(name, type, default)` does this for a typed value. The `_conv2_lmt(ctx)` helper of the `conv2` calculator
does it for a text field in one line.

## 5. Layout Keys

qCalc normally displays inputs in one column. Use layout options to change this.

For new calculators, use dynamic layout keys described below. For the classic split model, use `layout` with `inp1` and `out1`.

See also:

- `related-topics/info-dynamic-layout.md` (preferred for new calculators)
- `related-topics/info-specify-layout.md` (simple split layout)

### 5.1 Preferred dynamic layout keys

```python
'layout': 'tb',
'input_columns': 1,
'input_blocks': [
    {
        'column': 1,
        'tabs': [
            {'title': 'General', 'fields': ['x', 'y']},
            {'title': 'Advanced', 'fields': ['strict_*']},
        ],
    },
],
```

Dynamic layout lets you mix plain field blocks and tab blocks and place them by column.

### 5.2 Simple split layout keys

```python
'layout': 'tb',
'inp1': ['x-y'],
'out1': ['Sum'],
```

This model creates up to two sections by filtering fields into section 1 and placing remaining fields in section 2.


## 6. Follow-up Actions and Discovery

### 6.1 `step2`

`step2` adds buttons after a successful calculation. Every item has `step`, `caption`, and `spec`; a `run` action also needs `func`.

`'step': 'run'` to open another calculator (in the following example `bmr`) with parameter values pre-filled with current result:

```python
'step2': [
    {
        'step': 'run',
        'func': 'bmr',
        'caption': 'Calculate BMR',
        'spec': {'weight': 'weight', 'height': 'height'},
    },
],
```


`'step': 'chart'` to open a returned qCalc chart object in its chart calculator:

```python
'step2': [
    {
        'step': 'chart', 
        'caption': 'Explore chart', 
        'spec': {'field': 'chart'},
    },
],
```

### 6.2 `kins` and `tags`

`kins` lists related calculator IDs. qCalc resolves each one to its visible title:

```python
'kins': 'bmi, bmr, calorie'
```
Only include real, useful next calculators.

`tags` makes a calculator easier to find in catalog search:

```python
'tags': 'mortgage, loan, finance, monthly payment'
```

Only include short phrases a user would search for.

### 6.3 `xpr`, `url`, and `loop`

These switches control standard after-calculation controls:

```python
'xpr': False,   # Hide eva expression link.
'url': False,   # Hide the generated Browse link.
'loop': False,  # Hide the Redo action.
```

All default to `True`. qCalc automatically disables looping for rich results such as tables, charts, images, pages, and long text.

## 7. Advanced Trusted Markup and JavaScript

### 7.1 `script`

`script` is inserted as JavaScript on the calculator page, most often to provide a `showhide` callback. 
Treat it as reviewed application code. Do not place untrusted user text in it.

### 7.2 `onsubmit`

`onsubmit` runs in a jQuery submit handler immediately before the form is submitted. The calculator instance ID is available as `_cid`.

```python
'onsubmit': '''
if (!document.getElementById('id_' + _cid + '_email').value) {
    alert('Enter an email address before requesting this quote.');
    event.preventDefault();
}
''',
```

Use server-side validation for rules that protect data or business logic; browser code can be bypassed.

### 7.3 `inserts`

`inserts` renders trusted HTML at standard template positions: `card_top`, `form_top`, `form_bottom`, `out_top`, and `out_bottom`.

```python
'inserts': {
    'form_top': '<p>Measurements may be entered in ft, m, or cm.</p>',
    'out_bottom': '<p>Round up when buying full tins.</p>',
},
```

For reusable links and command buttons, prefer helpers such as `cal_link`, `page_link`, and `command_button` rather than 
constructing URLs and HTML by hand. Never interpolate untrusted content into an insert.

### 7.4 `template`

`template` selects a project-specific calculator template:

```python
'template': 'v4.27'
```

This is an advanced integration option. Most calculator authors should use the configured default.

## 8. Parameterized Metadata

An `__info()` function accepting a parameter named `__info` is now obsolete.


## 9. DotDict Notation

For an easier and more readable way to create the dictionary returned by `__info()`, calculator authors can use qCalc's `dd()` (`DotDict`) helper. It allows nested information to be defined using dot notation, reducing the need for `{}` and making complex `__info()` structures easier to read. 

> See **[qCalc DotDict notation: Using `dd()` in `__info()`](related-topics/info-dot-dict-notation.md)** for examples and usage.


## 10. Author Checklist

1. Define `<calculator_name>__info()` beside the calculator function.
2. Add a plain-language `title` and a concise `desc` when the calculation needs context.
3. Match every metadata field name to a parameter exactly.
4. Use `schema` for meaningful choices, labels, help text, and widgets.
5. Test every `autofill`, `related`, `showhide`, `anyof`, and `reload` interaction in a browser.
6. Return correctly named outputs.
7. Use JavaScript and HTML hooks only for trusted, reviewed code.
8. Use user-friendly tags and titles that make the calculator discoverable.


