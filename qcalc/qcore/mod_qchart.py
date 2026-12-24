# SPDX-License-Identifier: MIT
# Copyright (c) 2024-2026 Debasish C Saha
# Responsibility: Build charts, calculate axis bounds and plot implicit lines.

import matplotlib.pyplot as plt
import matplotlib as mpl
from matplotlib.sankey import Sankey
from matplotlib.patches import FancyArrowPatch
from math import sin, cos
import io
import base64
import numpy as np
from statistics import fmean, stdev
import pandas as pd
import networkx as nx
from qutil import QThread, joinx
from .qd_datetime import QDateTime
import matplotlib.dates as mdates  # requires for 3D as 3D cant natively handle date axes
from datetime import date, datetime
import qconst

color_schemes = [
    'Accent', 'Accent_r', 'Blues', 'Blues_r', 'BrBG', 'BrBG_r', 'BuGn', 'BuGn_r', 'BuPu', 'BuPu_r', 'CMRmap',
    'CMRmap_r', 'Dark2', 'Dark2_r', 'GnBu', 'GnBu_r', 'Greens', 'Greens_r', 'Greys', 'Greys_r', 'OrRd', 'OrRd_r',
    'Oranges', 'Oranges_r', 'PRGn', 'PRGn_r', 'Paired', 'Paired_r', 'Pastel1', 'Pastel1_r', 'Pastel2', 'Pastel2_r',
    'PiYG', 'PiYG_r', 'PuBu', 'PuBuGn', 'PuBuGn_r', 'PuBu_r', 'PuOr', 'PuOr_r', 'PuRd', 'PuRd_r', 'Purples',
    'Purples_r', 'RdBu', 'RdBu_r', 'RdGy', 'RdGy_r', 'RdPu', 'RdPu_r', 'RdYlBu', 'RdYlBu_r', 'RdYlGn', 'RdYlGn_r',
    'Reds', 'Reds_r', 'Set1', 'Set1_r', 'Set2', 'Set2_r', 'Set3', 'Set3_r', 'Spectral', 'Spectral_r', 'Wistia',
    'Wistia_r', 'YlGn', 'YlGnBu', 'YlGnBu_r', 'YlGn_r', 'YlOrBr', 'YlOrBr_r', 'YlOrRd', 'YlOrRd_r', 'afmhot',
    'afmhot_r', 'autumn', 'autumn_r', 'binary', 'binary_r', 'bone', 'bone_r', 'brg', 'brg_r', 'bwr', 'bwr_r', 'cividis',
    'cividis_r', 'cool', 'cool_r', 'coolwarm', 'coolwarm_r', 'copper', 'copper_r', 'cubehelix', 'cubehelix_r', 'flag',
    'flag_r', 'gist_earth', 'gist_earth_r', 'gist_gray', 'gist_gray_r', 'gist_heat', 'gist_heat_r', 'gist_ncar',
    'gist_ncar_r', 'gist_rainbow', 'gist_rainbow_r', 'gist_stern', 'gist_stern_r', 'gist_yarg', 'gist_yarg_r',
    'gnuplot', 'gnuplot2', 'gnuplot2_r', 'gnuplot_r', 'gray', 'gray_r', 'hot', 'hot_r', 'hsv', 'hsv_r', 'inferno',
    'inferno_r', 'jet', 'jet_r', 'magma', 'magma_r', 'nipy_spectral', 'nipy_spectral_r', 'ocean', 'ocean_r', 'pink',
    'pink_r', 'plasma', 'plasma_r', 'prism', 'prism_r', 'rainbow', 'rainbow_r', 'seismic', 'seismic_r', 'spring',
    'spring_r', 'summer', 'summer_r', 'tab10', 'tab10_r', 'tab20', 'tab20_r', 'tab20b', 'tab20b_r', 'tab20c',
    'tab20c_r', 'terrain', 'terrain_r', 'turbo', 'turbo_r', 'twilight', 'twilight_r', 'twilight_shifted',
    'twilight_shifted_r', 'viridis', 'viridis_r', 'winter', 'winter_r'
]

legend_locations = [
    'none',
    'upper left out', 'upper center out', 'upper right out',
    'lower left out', 'lower center out', 'lower right out',
    'left upper out', 'left center out', 'left lower out',
    'right upper out', 'right center out', 'right lower out',
    'upper left', 'upper center', 'upper right',
    'lower left', 'lower center', 'lower right',
    'center left', 'center', 'center right',
    'right', 'best',
]


def auto_limit_bounds(
    values,
    *,
    padding_ratio: float = 0.12,
    min_padding_ratio: float = 0.05,
    epsilon: float = 1e-10,
) -> tuple[float, float]:
    """Return padded plot limits that tightly frame the supplied values."""
    values = np.asarray(values, dtype=float)
    if not values.size or not np.isfinite(values).all():
        raise ValueError("Plot limits require non-empty, finite values")
    min_value = float(np.min(values))
    max_value = float(np.max(values))

    span = max_value - min_value
    reference = max(abs(min_value), abs(max_value), 1.0)
    padding = max(span * padding_ratio, reference * min_padding_ratio)

    if span <= epsilon:
        center = min_value
        return (center - padding, center + padding)

    return (min_value - padding, max_value + padding)


def plot_implicit_line(
    ax,
    a: float,
    b: float,
    c: float,
    x_values,
    *,
    label: str | None = None,
    linestyle: str | None = None,
    epsilon: float = 1e-10,
):
    """Draw an implicit line ax + by = c, handling vertical lines too."""
    if abs(b) > epsilon:
        y_values = (c - a * x_values) / b
        kwargs = {"label": label}
        if linestyle is not None:
            kwargs["linestyle"] = linestyle
        return ax.plot(x_values, y_values, **kwargs)

    if abs(a) > epsilon:
        x_value = c / a
        kwargs = {"label": label}
        if linestyle is not None:
            kwargs["linestyle"] = linestyle
        return [ax.axvline(x_value, **kwargs)]

    return []


class QChart:
    """Create charts and other visual results for a calculator.

    ``width`` is the image width in pixels. ``aspect`` is height divided by
    width; leave it as ``0`` to use the configured chart height. Choose
    ``color_scheme`` from ``color_schemes``. ``xtype`` controls how values on
    the horizontal axis are interpreted.

    Create a chart, call the appropriate ``render_*`` method with your data,
    and return the rendered result from your calculator.

    Example:
        ``QChart(width=700, aspect=0.5, color_scheme='viridis')``
    """

    def __init__(self, width: int = None, aspect: float = 0.0,
                 color_scheme=None, xtype=float):
        # | width in pixel, aspect is the ratio of height and width (h=a*w)
        # | both the width and aspect are optional

        self.color_scheme = color_scheme or QThread.get_pref('chart_color_scheme', 'tab20')

        # | Handle width and height
        self.width = width or QThread.get_pref('chart_width', qconst.CHART_WIDTH)
        self.height = int(self.width * aspect) if aspect > 0.0 else QThread.get_pref('chart_height', qconst.CHART_HEIGHT)
        self.figsize = (self.width / 100, self.height / 100)
        self.aspect = self.height / self.width

        # | Backend for rendering without GUI
        # https://stackoverflow.com/questions/52839758/matplotlib-and-runtimeerror-main-thread-is-not-in-main-loop
        plt.switch_backend('agg')
        plt.set_loglevel('WARNING')

        self.b64 = None
        self.fig, self.ax = None, None  # | Placeholder for figure and axis objects
        self.projection = None

        # | optional saved data
        self.data = None
        self.chtype = None
        self.dtype_x = xtype
        self.legend_loc = QThread.get_pref('chart_legend', 'lower center out')
        self.legend_loc_best = None
        self.legend_labels = None

    def __str__(self):
        if self.b64 is None:
            return 'Chart image not rendered'
        return f'Chart image base64 size {len(self.b64)} bytes'

    def set_labels(self, xlabel=None, ylabel=None, zlabel=None, title=None, grid=False):
        """Set axis labels and the chart title, and optionally show a grid."""
        if xlabel: self.ax.set_xlabel(xlabel)
        if ylabel: self.ax.set_ylabel(ylabel)
        if zlabel: self.ax.set_zlabel(zlabel)
        if title: self.ax.set_title(title, pad=20)
        if grid: self.ax.grid()
        # if aspect > 0.0: self.ax.set_aspect(aspect)

    def set_legend(self, labels, loc=None):
        """Set legend labels and optionally choose a location from ``legend_locations``."""
        self.legend_labels = labels
        self.legend_loc = loc or self.legend_loc
        if self.legend_loc == 'best':
            self.legend_loc = self.legend_loc_best or 'best'

    def show_legend(self):
        """Draw the legend using the labels and location set by ``set_legend()``."""
        outside = {
            'upper left out': (0, 1.01), 'upper center out': (.5, 1.01), 'upper right out': (1, 1.01),
            'lower left out': (0, -0.25 / self.aspect), 'lower center out': (0.5, -0.25 / self.aspect),
            'lower right out': (1, -0.25 / self.aspect),
            'left upper out': (-0.2, 1), 'left center out': (-0.2, 0.5), 'left lower out': (-0.2, 0),
            'right upper out': (1.05, 1), 'right center out': (1.05, 0.5), 'right lower out': (1.05, 0)
        }
        inside = [
            'upper left', 'upper center', 'upper right',
            'lower left', 'lower center', 'lower right',
            'center left', 'center', 'center right',
            'right', 'best',
        ]

        loc = self.legend_loc
        labels = self.legend_labels
        if loc == 'none':
            return
        elif loc == 'upper left out':
            self.ax.legend(loc='lower left', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels)
        elif loc == 'upper center out':
            ncol = 2 if len(labels) > 4 else 1
            self.ax.legend(loc='lower center', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels, ncol=ncol)
        elif loc == 'upper right out':
            self.ax.legend(loc='lower right', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels)
        elif loc == 'lower left out':
            self.ax.legend(loc='upper left', bbox_to_anchor=outside[loc], borderaxespad=1, labels=labels)
        elif loc == 'lower center out':
            ncol = 2 if len(labels) > 4 else 1
            self.ax.legend(loc='upper center', bbox_to_anchor=outside[loc], borderaxespad=1, labels=labels, ncol=ncol)
        elif loc == 'lower right out':
            self.ax.legend(loc='upper right', bbox_to_anchor=outside[loc], borderaxespad=1, labels=labels)
        elif loc == 'left upper out':
            self.ax.legend(loc='upper right', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels)
        elif loc == 'left center out':
            self.ax.legend(loc='center right', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels)
        elif loc == 'left lower out':
            self.ax.legend(loc='lower right', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels)
        elif loc == 'right upper out':
            self.ax.legend(loc='upper left', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels)
        elif loc == 'right center out':
            self.ax.legend(loc='center left', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels)
        elif loc == 'right lower out':
            self.ax.legend(loc='lower left', bbox_to_anchor=outside[loc], borderaxespad=0., labels=labels)
        elif loc in inside:
            self.ax.legend(loc=loc, borderaxespad=0., labels=labels)

        self.fig.tight_layout()
        # self.fig.tight_layout(rect=[0, 0.1, 1, 1])  # Adjust the rect to give more space at the bottom

    def save_data(self, data, chtype):
        """Attach source ``data`` and a chart-type label ``chtype`` to this chart."""
        self.data = data
        self.chtype = chtype

    def fig2b64(self):
        """Convert the current figure to a base64 PNG image and close the figure."""
        buf = io.BytesIO()
        self.fig.savefig(buf)
        # self.fig.savefig(buf, format='png', bbox_inches='tight')
        self.b64 = base64.b64encode(buf.getvalue()).decode()
        buf.close()
        plt.close(self.fig)

    def chart(self):
        """Return the rendered base64 chart image, or ``None`` before rendering."""
        return self.b64

    def create_figure(self, projection=None):
        """Create a 2D or 3D figure and axis."""
        self.projection = projection
        if self.projection is None:
            subplot_kw = {}
        else:
            subplot_kw = {"projection": self.projection}

        self.fig, self.ax = plt.subplots(figsize=self.figsize, subplot_kw=subplot_kw)
        return self.fig, self.ax

    def render_done(self):
        """Finish the chart by formatting labels, adding the legend, and encoding the image."""
        if self.projection == '3d':
            # for 2d native support available for dates
            # Set padding for the X-axis ticks and labels
            if self.dtype_x == date:
                self.ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
            elif self.dtype_x == datetime:
                self.ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d %H:%M:%S'))

        # x_ticks = [label.get_text() for label in self.ax.get_xticklabels()]
        if self.ax is not None:
            x_ticks = [label.get_text() for label in self.ax.get_xticklabels()]
        else:
            # Handle the case where self.ax is None e.g. word_cloud chart
            x_ticks = []

        if x_ticks:
            count_label = len(x_ticks)
            max_label_length = max(len(label) for label in x_ticks)
            rotate_x = (count_label * max_label_length) > int((self.width - 120) / 12)
            if rotate_x:
                labelpad = max_label_length * 3
                self.ax.set_xlabel(self.ax.get_xlabel(), labelpad=labelpad)
                plt.gcf().autofmt_xdate()

        if self.legend_labels and self.legend_loc != 'none': self.show_legend()
        self.fig2b64()

    def _normalize_mark_points(self, mark):
        if mark is None:
            return []

        if isinstance(mark, np.ndarray):
            points = mark.tolist()
        else:
            points = list(mark)

        if not points:
            return []

        first = points[0]
        if isinstance(first, (int, float, np.integer, np.floating)):
            return [points]

        return [list(point) for point in points]

    def _normalize_mark_labels(self, label, count):
        if label is None:
            return [None] * count

        if isinstance(label, str):
            labels = [label]
        elif isinstance(label, np.ndarray):
            labels = label.tolist()
        elif isinstance(label, (list, tuple)):
            labels = list(label)
        else:
            labels = [label]

        if not labels:
            return [None] * count

        if len(labels) == 1 and count > 1:
            labels = labels * count
        elif len(labels) < count:
            labels = labels + [labels[-1]] * (count - len(labels))

        return labels[:count]

    def _draw_mark(self, mark, label=None, show_axis_guides=True, color='red', size=60):
        if self.fig is None or self.ax is None:
            raise ValueError('Cannot mark a chart before rendering it')

        if getattr(self.ax, 'name', '') == 'polar':
            raise ValueError('Marking is not supported for polar charts')

        points = self._normalize_mark_points(mark)
        if not points:
            return self

        is_3d = self.projection == '3d'
        labels = self._normalize_mark_labels(label, len(points))

        for index, point in enumerate(points):
            point_label = labels[index]

            if is_3d:
                if len(point) != 3:
                    raise ValueError('Mark must contain exactly 3 values: x, y, z')
                x_sol, y_sol, z_sol = point
                self.ax.scatter([x_sol], [y_sol], [z_sol], color=color, s=size)
                if point_label:
                    self.ax.text(x_sol, y_sol, z_sol, f' {point_label}', color=color)
                if show_axis_guides:
                    z_min, _ = self.ax.get_zlim()
                    self.ax.plot([x_sol, x_sol], [y_sol, y_sol], [z_min, z_sol], color=color, linestyle=':')
                    self.ax.plot([x_sol, x_sol], [y_sol, self.ax.get_ylim()[0]], [z_min, z_min], color=color, linestyle=':')
                    self.ax.plot([x_sol, self.ax.get_xlim()[0]], [y_sol, y_sol], [z_min, z_min], color=color, linestyle=':')
            else:
                if len(point) != 2:
                    raise ValueError('Mark must contain exactly 2 values: x, y')
                x_sol, y_sol = point
                self.ax.scatter([x_sol], [y_sol], color=color, s=size)
                if point_label:
                    self.ax.annotate(
                        f' {point_label}',
                        xy=(x_sol, y_sol),
                        xytext=(6, 6),
                        textcoords='offset points',
                        color=color,
                    )
                if show_axis_guides:
                    self.ax.axvline(x=x_sol, color=color, linestyle=':', alpha=0.6)
                    self.ax.axhline(y=y_sol, color=color, linestyle=':', alpha=0.6)

    def mark(self, mark, label=None, show_axis_guides=True, color='red', size=60):
        """Mark one or more points on the current chart and refresh the image."""
        self._draw_mark(mark, label=label, show_axis_guides=show_axis_guides, color=color, size=size)
        self.fig.canvas.draw_idle()
        self.fig2b64()
        return self

    def render_surface3d(self, xvals: list | None = None, yvals: list | None = None, zvals2d: list | None = None,
                         xlabel='x', ylabel='y', zlabel='z', title='z vs x,y', surface_type='Surface'):
        """Render a 3D surface plot."""
        if xvals is None: xvals = []
        if yvals is None: yvals = []

        zvals2d = zvals2d or []

        X, Y = np.meshgrid(np.array(xvals), np.array(yvals))
        Z = np.array(zvals2d)

        fig, ax = self.create_figure("3d")

        if surface_type == 'Contour':
            ax.contour(X, Y, Z, cmap=self.color_scheme, antialiased=False)
        elif surface_type == 'Contourf':
            ax.contourf(X, Y, Z, cmap=self.color_scheme, antialiased=False)
        elif surface_type == 'Wireframe':
            ax.plot_wireframe(X, Y, Z, rstride=10, cstride=10)
        # elif surface_type == 'Surface':
        else:  # Default to Surface plot type 'Surface'
            ax.plot_surface(X, Y, Z, cmap=self.color_scheme, antialiased=False)
        self.set_labels(xlabel, ylabel, zlabel, title, grid=True)
        self.render_done()

    def render_line3d(self, xvals: list | None = None, yvals: list | None = None, zvals: list | None = None,
                      xlabel='x', ylabel='y', zlabel='z', title='z vs x,y'):
        """Render a 3D line plot."""
        if xvals is None: xvals = []
        if yvals is None: yvals = []
        if zvals is None: zvals = []

        fig, ax = self.create_figure("3d")
        ax.plot3D(xvals, yvals, zvals, 'red', linewidth=1)
        self.set_labels(xlabel, ylabel, zlabel, title, grid=True)
        self.render_done()

    @staticmethod
    def _select_tick_positions(total_points, max_ticks):
        if total_points <= 0:
            return []
        if max_ticks is None or max_ticks <= 0 or total_points <= max_ticks:
            return list(range(total_points))

        step = (total_points - 1) / (max_ticks - 1)
        positions = sorted({int(round(i * step)) for i in range(max_ticks)})
        if positions[0] != 0:
            positions.insert(0, 0)
        if positions[-1] != total_points - 1:
            positions.append(total_points - 1)
        return positions

    def render_lines(self, xvals: list | None = None, yvalsm: list | None = None,
                     xlabel='x', ylabels: list | None = None, ylabel='y', title='y vs x',
                     x_tick_positions: list | None = None, x_tick_labels: list | None = None,
                     x_tick_rotation: float | int | None = None,
                     x_tick_max_labels: int | None = None):
        """Render line chart(s)."""
        if xvals is None: xvals = []
        if yvalsm is None: yvalsm = []
        if ylabels is None: ylabels = ['y']

        fig, ax = self.create_figure()
        for i, yvals in enumerate(yvalsm):
            label = ylabels[i] if i < len(ylabels) else f'y{i + 1}'
            ax.plot(xvals, yvals, label=label)

        if x_tick_positions is None and x_tick_labels is not None and x_tick_max_labels is not None:
            limit = min(len(xvals), len(x_tick_labels))
            positions = self._select_tick_positions(limit, x_tick_max_labels)
            ax.set_xticks([xvals[p] for p in positions])
            ax.set_xticklabels([x_tick_labels[p] for p in positions])
        elif x_tick_positions is not None and x_tick_labels is not None:
            ax.set_xticks(x_tick_positions)
            ax.set_xticklabels(x_tick_labels)
        elif x_tick_max_labels is not None and len(xvals) > 0:
            positions = self._select_tick_positions(len(xvals), x_tick_max_labels)
            ax.set_xticks([xvals[p] for p in positions])
            ax.set_xticklabels([str(xvals[p]) for p in positions])

        if x_tick_rotation is not None:
            for tick in ax.get_xticklabels():
                tick.set_rotation(x_tick_rotation)

        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title, grid=True)
        if ylabels: self.set_legend(ylabels)
        self.render_done()

    def render_stack(self, xvals: list | None = None, yvalsm: list | None = None,
                     xlabel='x', ylabels: list | None = None, ylabel='y', title='Stack Plot'):
        """Render a stack plot."""
        if xvals is None: xvals = []
        if yvalsm is None: yvalsm = []

        fig, ax = self.create_figure()
        ax.stackplot(xvals, yvalsm, labels=ylabels, colors=self.get_colors(len(yvalsm)))
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title)
        if ylabels: self.set_legend(ylabels)
        self.render_done()

    @staticmethod
    def _to_date_num(value):
        raw = value.val if isinstance(value, QDateTime) else value
        if isinstance(raw, datetime):
            return mdates.date2num(raw), (raw.time() != datetime.min.time())
        if isinstance(raw, date):
            return mdates.date2num(raw), False
        return None, False

    def _prepare_date_axis_series(self, yvalsm):
        has_time_component = False
        date_nums = []
        absolute_series = []
        all_date_like = bool(yvalsm)

        for values in yvalsm:
            converted_values = []
            for value in values:
                if pd.isna(value):
                    converted_values.append(np.nan)
                    continue
                date_num, has_time = self._to_date_num(value)
                if date_num is None:
                    all_date_like = False
                    break
                has_time_component = has_time_component or has_time
                date_nums.append(date_num)
                converted_values.append(date_num)
            if not all_date_like:
                break
            absolute_series.append(converted_values)

        if not all_date_like or not date_nums:
            return False, False, None, yvalsm

        date_axis_base = min(date_nums)
        shifted_series = []
        for values in absolute_series:
            shifted_series.append([
                np.nan if pd.isna(value) else value - date_axis_base
                for value in values
            ])
        return True, has_time_component, date_axis_base, shifted_series

    @staticmethod
    def _apply_date_axis_format(axis, has_time_component):
        axis.set_major_locator(mdates.AutoDateLocator())
        if has_time_component:
            axis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d %H:%M:%S'))
        else:
            axis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))

    def render_bars(self, xvals: list | None = None, yvalsm: list | None = None,
                    xlabel='x', ylabels: list | None = None, ylabel='y', title='Bar Chart', vertical=True):
        """Render a bar chart."""
        if xvals is None: xvals = []
        if yvalsm is None: yvalsm = []
        use_date_axis, has_time_component, date_axis_base, converted_yvalsm = self._prepare_date_axis_series(yvalsm)

        fig, ax = self.create_figure()
        n_series = len(converted_yvalsm)
        if n_series == 0:
            self.set_labels(xlabel=xlabel if vertical else ylabel, ylabel=ylabel if vertical else xlabel, title=title)
            self.render_done()
            return
        width = 0.8 / n_series
        colors = self.get_colors(n_series)

        if vertical:
            x = np.arange(len(xvals))
            for i, values in enumerate(converted_yvalsm):
                offset = (i - (n_series - 1) / 2) * width
                if use_date_axis:
                    ax.bar(x + offset, values, width=width, bottom=date_axis_base, color=colors[i],
                           label=ylabels[i] if ylabels else None)
                else:
                    ax.bar(x + offset, values, width=width, color=colors[i],
                           label=ylabels[i] if ylabels else None)

            ax.set_xticks(x)
            ax.set_xticklabels(xvals)
            self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title)
            if use_date_axis:
                self._apply_date_axis_format(ax.yaxis, has_time_component)

        else:
            y = np.arange(len(xvals))
            for i, values in enumerate(converted_yvalsm):
                offset = (i - (n_series - 1) / 2) * width
                if use_date_axis:
                    ax.barh(y + offset, values, height=width, left=date_axis_base, color=colors[i],
                            label=ylabels[i] if ylabels else None)
                else:
                    ax.barh(y + offset, values, height=width, color=colors[i],
                            label=ylabels[i] if ylabels else None)

            ax.set_yticks(y)
            ax.set_yticklabels(xvals)
            self.set_labels(xlabel=ylabel, ylabel=xlabel, title=title)
            if use_date_axis:
                self._apply_date_axis_format(ax.xaxis, has_time_component)

        if ylabels: ax.legend()
        self.render_done()

    def render_bar(self, labels, vals, label='y', title='Bar Chart', vertical=True):
        """Render a bar chart."""
        use_date_axis, has_time_component, date_axis_base, converted_series = self._prepare_date_axis_series([vals])
        converted_vals = converted_series[0] if converted_series else vals

        fig, ax = self.create_figure()
        colors = self.get_colors(len(labels))
        if vertical:
            if use_date_axis:
                ax.bar(labels, converted_vals, bottom=date_axis_base, color=colors)
                self._apply_date_axis_format(ax.yaxis, has_time_component)
            else:
                ax.bar(labels, vals, color=colors)
            self.set_labels(ylabel=label, title=title)
        else:
            if use_date_axis:
                ax.barh(labels, converted_vals, left=date_axis_base, color=colors)
                self._apply_date_axis_format(ax.xaxis, has_time_component)
            else:
                ax.barh(labels, vals, color=colors)
            self.set_labels(xlabel=label, title=title)

        self.render_done()

    def render_scatter(self, xvals, yvals, names, xlabel='x', ylabel='y', title='y vs x'):
        """Render a scatter plot."""
        fig, ax = self.create_figure()
        ax.scatter(xvals, yvals, color='red')
        for i, name in enumerate(names):
            ax.text(xvals[i], yvals[i], name, fontsize=10, ha='left', va='top', color='black')
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title, grid=True)
        self.render_done()

    def render_pie(self, labels, vals, title='Pie Chart', show_pct=True, shadow=False, radius=1.0,
                   show_labels=True, legend='none', labels_include=None):
        """Render a pie chart."""
        if labels_include is None:
            labels_include = ['label']
        fig, ax = self.create_figure()
        colors = self.get_colors(len(labels))
        autopct = '%1.2f%%' if show_pct else ''
        composed_labels = []
        for i in range(len(labels)):
            composed_labels.append(
                joinx((labels[i] if 'label' in labels_include else '',
                       '{:.2f}'.format(vals[i]) if 'value' in labels_include else ''), ', '))

        wedges, _, _ = ax.pie(vals, labels=composed_labels, autopct=autopct, colors=colors, shadow=shadow,
                              radius=radius, labeldistance=1.1 if show_labels else None)
        self.set_labels(title=title)
        self.set_legend(labels=labels, loc=legend)
        self.render_done()

    def render_pareto(self, x, y, ylabel='Count', title='Pareto Chart'):
        """Render a Pareto chart."""
        # | https://tylermarrs.com/posts/pareto-plot-with-matplotlib/
        fig, ax = self.create_figure()
        colors = self.get_colors(len(x))
        df = pd.DataFrame({'x': x, 'y': y}).sort_values(by='y', ascending=False)
        x = df["x"].values
        y = df["y"].values
        ax.bar(df["x"], df['y'], color=colors)
        self.set_labels(ylabel=ylabel, title=title)

        # Overlay cumulative percentage line
        ax2 = ax.twinx()
        weights = y / y.sum()
        cumsum = weights.cumsum() * 100
        ax2.plot(x, cumsum, '-ro', alpha=0.5)
        ax2.set_ylabel('', color='r')
        ax2.tick_params('y', colors='r')
        self.render_done()

    def render_histogram(self, values, bin_count, density=True, xlabel='Value', ylabel='Frequency',
                         title='Histogram'):
        """Render a Histogram."""
        fig, ax = self.create_figure()
        mu = fmean(values)
        sigma = stdev(values)
        n, bins, patches = ax.hist(values, bin_count, density=density)  # , color='green'
        if density:
            y = ((1 / (np.sqrt(2 * np.pi) * sigma)) *
                 np.exp(-0.5 * (1 / sigma * (bins - mu)) ** 2))
            ax.plot(bins, y, '--')

        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title + fr', $\mu={mu:.2f}$, $\sigma={sigma:.2f}$')
        self.render_done()

    def render_network(self, node_df: pd.DataFrame, edge_df: pd.DataFrame,
                       title: str = 'Network Diagram', edge_label=True):
        """Render a network diagram."""
        _, _ = self.create_figure()
        G = nx.Graph()

        node_cols = node_df.columns
        for index, row in node_df.iterrows():
            G.add_node(row[node_cols[0]], pos=(float(row[node_cols[1]]), float(row[node_cols[2]])))

        edge_cols = edge_df.columns
        for index, row in edge_df.iterrows():
            G.add_edge(row[edge_cols[1]], row[edge_cols[2]], edge_id=row[edge_cols[0]])

        # Get node positions from the graph
        node_positions = {node: pos['pos'] for node, pos in G.nodes(data=True)}

        # Draw nodes and edges
        nx.draw(G, pos=node_positions, with_labels=True, font_size=8, font_color='white', font_weight='bold')
        nx.draw_networkx_nodes(G, pos=node_positions, node_size=500)
        nx.draw_networkx_edges(G, pos=node_positions, arrowsize=16, arrows=True, arrowstyle='->')

        # Draw edge labels
        if edge_label:
            edge_labels = {(node1, node2): edge_id for (node1, node2, edge_id) in G.edges(data='edge_id')}
            nx.draw_networkx_edge_labels(G, pos=node_positions, edge_labels=edge_labels)

        self.set_labels(title=title)
        self.render_done()

    def get_colors(self, n):
        """Get a list of colors from the current color scheme."""
        cmap = mpl.colormaps[self.color_scheme]
        colors = cmap(np.linspace(0, 1, n))
        return colors

    def render_heatmap(self, data, x_labels=None, y_labels=None, title='Heatmap'):
        """Render a heatmap."""
        fig, ax = self.create_figure()
        cax = ax.imshow(data, cmap=self.color_scheme, interpolation='nearest')

        # Add color bar
        fig.colorbar(cax)

        # Set labels and title
        ax.set_xlabel('X-axis' if x_labels is None else x_labels)
        ax.set_ylabel('Y-axis' if y_labels is None else y_labels)
        self.set_labels(title=title)
        return self.render_done()

    def render_box(self, data2d, labels=None, title='Boxplot'):
        """Render a boxplot."""
        fig, ax = self.create_figure()
        ax.boxplot(data2d, labels=labels)
        self.set_labels(title=title)
        self.render_done()

    def render_violinplot(self, data2d, labels=None, title='Violin Plot'):
        """Render a violin plot."""
        fig, ax = self.create_figure()
        ax.violinplot(data2d, showmeans=False, showmedians=True)
        if labels:
            ax.set_xticks(range(1, len(labels) + 1))
            ax.set_xticklabels(labels)
        self.set_labels(title=title)
        self.render_done()

    def render_scatter3d(self, xvals, yvals, zvals, xlabel='x', ylabel='y', zlabel='z', title='3D Scatter'):
        """Render a 3D scatter plot."""
        fig, ax = self.create_figure('3d')
        ax.scatter(xvals, yvals, zvals, c='r', marker='o')
        self.set_labels(xlabel, ylabel, zlabel, title)
        self.render_done()

    def render_radar(self, values, labels, title='Radar Chart'):
        """Render a radar chart."""
        fig, ax = self.create_figure()
        num_vars = len(labels)

        angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
        values += values[:1]
        angles += angles[:1]

        ax.fill(angles, values, color='red', alpha=0.25)
        ax.plot(angles, values, color='red', linewidth=2)
        ax.set_yticklabels([])
        ax.set_xticks(angles[:-1])
        ax.set_xticklabels(labels)

        self.set_labels(title=title)
        self.render_done()

    def render_contour3d(self, xvals, yvals, zvals, xlabel='x', ylabel='y', zlabel='z', title='3D Contour'):
        """Render a 3D contour plot."""
        xvals_ = np.array(xvals, dtype=self.dtype_x)
        yvals_ = np.array(yvals, dtype=float)
        zvals_ = np.array(zvals, dtype=float)
        fig, ax = self.create_figure('3d')
        X, Y = np.meshgrid(xvals_, yvals_)
        ax.contour3D(X, Y, zvals_, 50, cmap=self.color_scheme)
        self.set_labels(xlabel, ylabel, zlabel, title)
        self.render_done()

    def render_errorbar(self, xvals, yvals, yerr, xlabel='x', ylabel='y', title='Error Bar Chart'):
        """Render a line chart with error bars."""
        fig, ax = self.create_figure()
        ax.errorbar(xvals, yvals, yerr=yerr, fmt='-o', color='blue')
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title, grid=True)
        self.render_done()

    def render_qqplot(self, data, title='QQ Plot'):
        """Render a QQ plot."""
        fig, ax = self.create_figure()
        from scipy import stats
        stats.probplot(data, dist="norm", plot=ax)
        self.set_labels(title=title)
        self.render_done()

    def render_gantt(self, tasks, start_dates, end_dates, title='Gantt Chart'):
        """Render a Gantt chart."""
        fig, ax = self.create_figure()
        for task, start, end in zip(tasks, start_dates, end_dates):
            ax.barh(task, end - start, left=start)
        self.set_labels(title=title, grid=True)
        self.render_done()

    def render_surface_contour3d(self, xvals, yvals, zvals2d, xlabel='x', ylabel='y', zlabel='z',
                                 title='3D Surface Contour'):
        """Render a 3D surface plot with contour projections."""
        X, Y = np.meshgrid(np.array(xvals, dtype=self.dtype_x), np.array(yvals, dtype=float))
        Z = np.array(zvals2d, dtype=float)

        fig, ax = self.create_figure('3d')
        surf = ax.plot_surface(X, Y, Z, cmap=self.color_scheme, alpha=0.6)
        _ = ax.contour3D(X, Y, Z, 50, cmap=self.color_scheme, linewidths=0.5)
        fig.colorbar(surf, ax=ax)
        self.set_labels(xlabel=xlabel, ylabel=ylabel, zlabel=zlabel, title=title)
        self.render_done()

    def render_mesh3d(self, xvals, yvals, zvals2d, xlabel='x', ylabel='y', zlabel='z', title='3D Mesh Plot'):
        """Render a 3D mesh plot."""
        X, Y = np.meshgrid(np.array(xvals, dtype=self.dtype_x), np.array(yvals, dtype=float))
        Z = np.array(zvals2d, dtype=float)

        fig, ax = self.create_figure('3d')
        ax.plot_wireframe(X, Y, Z, cmap=self.color_scheme)
        self.set_labels(xlabel=xlabel, ylabel=ylabel, zlabel=zlabel, title=title)
        self.render_done()

    def render_sankey(self, flows, labels, orientations=None, title='Sankey Diagram'):
        """Render a Sankey diagram."""
        fig, ax = self.create_figure()
        if orientations is None:
            orientations = [0] * len(labels)
        sankey = Sankey(ax=ax, unit=None)
        sankey.add(flows=flows, labels=labels, orientations=orientations)
        sankey.finish()
        self.set_labels(title=title)
        self.render_done()

    def render_dendrogram(self, linkage_matrix, xlabel, ylabel, title='Dendrogram'):
        """Render a dendrogram."""
        from scipy.cluster.hierarchy import dendrogram
        fig, ax = self.create_figure()
        dendrogram(np.array(linkage_matrix, dtype=float), ax=ax)
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title)
        self.render_done()

    def render_surface3d_error(self, xvals, yvals, zvals2d, zerror, xlabel='x', ylabel='y', zlabel='z',
                               title='3D Surface with Error', surface_type='Surface'):
        """Render a 3D surface plot with error bars."""
        X, Y = np.meshgrid(np.array(xvals), np.array(yvals))
        Z = np.array(zvals2d)
        Z_error = np.array(zerror)

        fig, ax = self.create_figure(projection='3d')

        if surface_type == 'Contour':
            ax.contour(X, Y, Z, cmap=self.color_scheme, antialiased=False)
        elif surface_type == 'Contourf':
            ax.contourf(X, Y, Z, cmap=self.color_scheme, antialiased=False)
        elif surface_type == 'Wireframe':
            ax.plot_wireframe(X, Y, Z, rstride=10, cstride=10)
        # elif surface_type == 'Surface':
        else:  # Default to Surface plot type 'Surface'
            ax.plot_surface(X, Y, Z, cmap=self.color_scheme, antialiased=False)
            # _ = ax.plot_surface(X, Y, Z, cmap=self.color_scheme, alpha=0.7)

        ax.errorbar(X.ravel(), Y.ravel(), Z.ravel(), zerr=Z_error.ravel(), fmt='o', color='black', alpha=0.3)
        self.set_labels(xlabel=xlabel, ylabel=ylabel, zlabel=zlabel, title=title)
        self.render_done()

    def render_bubble_chart(self, xvals, yvals, sizes, xlabel='x', ylabel='y', title='Bubble Chart'):
        """Render a bubble chart."""
        fig, ax = self.create_figure()
        scatter = ax.scatter(xvals, yvals, s=sizes, alpha=0.5, c=sizes, cmap='viridis', edgecolors='w')
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title)
        fig.colorbar(scatter, ax=ax, label='Bubble Size')
        self.render_done()

    def render_polar_chart(self, radii, theta, xlabel='Theta', ylabel='Radius', title='Polar Chart'):
        """Render a polar chart."""
        fig, ax = self.create_figure()
        ax = fig.add_subplot(111, polar=True)
        ax.plot(theta, radii, marker='o')
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title)
        self.render_done()

    def render_area_chart(self, xvals, yvals, xlabel='x', ylabel='y', title='Area Chart'):
        """Render an area chart."""
        fig, ax = self.create_figure()
        ax.fill_between(xvals, yvals, color='blue', alpha=0.5)
        ax.plot(xvals, yvals, color='blue', linewidth=2)
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title)
        self.render_done()

    def render_waterfall_chart(self, xvals, yvals, labels=None, xlabel='x', ylabel='y', title='Waterfall Chart'):
        """Render a waterfall chart."""
        fig, ax = self.create_figure()

        # Ensure yvals is a numeric list
        yvals = np.array(yvals, dtype=float)

        # Calculate cumulative values for the waterfall effect
        cumulative = np.cumsum(yvals)
        starts = np.hstack(([0], cumulative[:-1]))  # Previous cumulative values
        changes = yvals

        ax.bar(xvals, changes, bottom=starts, color=['green' if change >= 0 else 'red' for change in changes])
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title, grid=True)

        if labels:
            for i, label in enumerate(labels):
                ax.text(xvals[i], starts[i] + changes[i] / 2, label, ha='center', va='center')

        self.render_done()

    def render_tornado_chart(self, labels, low_vals, high_vals,
                             xlabel='Impact', ylabel='Factor', title='Tornado Chart',
                             show_values=True):
        """Render a tornado chart from low/high impacts per factor."""
        labels = list(labels)
        low_vals = np.array(low_vals, dtype=float)
        high_vals = np.array(high_vals, dtype=float)
        if len(labels) != len(low_vals) or len(labels) != len(high_vals):
            raise ValueError('labels, low_vals, and high_vals must have the same length')

        fig, ax = self.create_figure()
        y = np.arange(len(labels), dtype=float)
        bar_height = 0.36
        colors = self.get_colors(2)

        ax.barh(y - bar_height / 2, low_vals, height=bar_height, color=colors[0], label='Low')
        ax.barh(y + bar_height / 2, high_vals, height=bar_height, color=colors[1], label='High')
        ax.axvline(0.0, color='black', linewidth=1)

        if show_values:
            for ypos, val in zip(y - bar_height / 2, low_vals):
                ha = 'left' if val >= 0 else 'right'
                x = val + (0.02 * max(abs(low_vals).max(), abs(high_vals).max()) if val >= 0
                           else -0.02 * max(abs(low_vals).max(), abs(high_vals).max()))
                ax.text(x, ypos, f'{val:.4g}', va='center', ha=ha)
            for ypos, val in zip(y + bar_height / 2, high_vals):
                ha = 'left' if val >= 0 else 'right'
                x = val + (0.02 * max(abs(low_vals).max(), abs(high_vals).max()) if val >= 0
                           else -0.02 * max(abs(low_vals).max(), abs(high_vals).max()))
                ax.text(x, ypos, f'{val:.4g}', va='center', ha=ha)

        ax.set_yticks(y)
        ax.set_yticklabels(labels)
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title, grid=True)
        self.set_legend(['Low', 'High'])
        self.render_done()

    def render_chord_diagram(self, matrix, labels, title='Chord Diagram'):
        """Render a chord diagram based on the matrix of connections."""
        fig, ax = self.create_figure()

        # Normalize matrix and labels
        matrix = np.array(matrix, dtype=float)
        n = len(labels)

        # Create angles for labels around a circle
        angles = np.linspace(0, 2 * np.pi, n, endpoint=False).tolist()
        angles += angles[:1]

        # Draw labels around the circle
        radius = 1.5
        for i, (angle, label) in enumerate(zip(angles[:-1], labels)):
            x = radius * cos(angle)
            y = radius * sin(angle)
            ax.text(x, y, label, ha='center', va='center', fontsize=12)

        # Draw arcs representing the connections based on the matrix
        for i in range(n):
            for j in range(i + 1, n):
                if matrix[i, j] > 0:
                    # Draw an arrow for each connection in the matrix
                    start_angle = angles[i]
                    end_angle = angles[j]
                    start = (radius * cos(start_angle), radius * sin(start_angle))
                    end = (radius * cos(end_angle), radius * sin(end_angle))
                    arrow = FancyArrowPatch(start, end, connectionstyle="arc3,rad=.5", color='blue', lw=matrix[i, j])
                    ax.add_patch(arrow)

        self.set_labels(title=title)
        ax.set_xlim([-2, 2])
        ax.set_ylim([-2, 2])
        ax.set_axis_off()
        self.render_done()

    def render_streamgraph(self, xvals, yvalsm, labels=None, xlabel='x', ylabel='y', title='Streamgraph'):
        """Render a streamgraph."""
        fig, ax = self.create_figure()
        ax.stackplot(xvals, yvalsm, labels=labels, baseline='wiggle', colors=self.get_colors(len(yvalsm)))
        self.set_labels(xlabel=xlabel, ylabel=ylabel, title=title)
        if labels: self.set_legend(labels)
        self.render_done()
