from dataclasses import dataclass, field
import math
import time
import tkinter
import tkinter.filedialog
import tkinter.messagebox
import traceback
from typing import Callable, Iterable

from .voronoi import Diagram, Edge, Segment, SitePoint, VoronoiNode


CANVAS_SIZE = 600

def _edges_to_strings(diagram: Diagram) -> list[str]:
    lines = []
    for e in diagram.edges:
        if e.slope.dx == 0 and e.slope.dy == 0:
            continue

        # Find t_hi and t_lo
        t_lo, t_hi = e.t_range
        if e.slope.dx == 0:
            if math.isinf(t_lo):
                t_inf_lo = math.floor(((0 if e.slope.dy > 0 else CANVAS_SIZE) - e.pivot_point.y) / e.slope.dy)
                t_lo = min(t_hi, t_inf_lo)
            if math.isinf(t_hi):
                t_inf_hi = math.ceil(((0 if e.slope.dy < 0 else CANVAS_SIZE) - e.pivot_point.y) / e.slope.dy)
                t_hi = max(t_lo, t_inf_hi)
        else:
            if math.isinf(t_lo):
                t_inf_lo = math.floor(((0 if e.slope.dx > 0 else CANVAS_SIZE) - e.pivot_point.x) / e.slope.dx)
                t_lo = min(t_hi, t_inf_lo)
            if math.isinf(t_hi):
                t_inf_hi = math.ceil(((0 if e.slope.dx < 0 else CANVAS_SIZE) - e.pivot_point.x) / e.slope.dx)
                t_hi = max(t_lo, t_inf_hi)

        ends = sorted(
            (
                round(e.pivot_point.x + e.slope.dx * t),
                round(e.pivot_point.y + e.slope.dy * t),
            )
            for t in (t_lo, t_hi)
        )
        if ends[0] == ends[1]:
            continue
        lines.append((ends[0], ends[1]))
    return [f"E {a[0]} {a[1]} {b[0]} {b[1]}\n" for a, b in sorted(lines)]

@dataclass(frozen=True)
class MergeView:
    discarded_edges: list[Edge | Segment]   = field(default_factory=list)
    new_edges: list[Edge]                   = field(default_factory=list)
    sites_l: list[tuple[int, int]]          = field(default_factory=list)
    edges_l: list[Edge]                     = field(default_factory=list)
    sites_r: list[tuple[int, int]]          = field(default_factory=list)
    edges_r: list[Edge]                     = field(default_factory=list)
    convex_hull_l: list[tuple[int, int]]    = field(default_factory=list)
    convex_hull_r: list[tuple[int, int]]    = field(default_factory=list)
    convex_hull: list[tuple[int, int]]      = field(default_factory=list)

    def clear(self): 
        self.discarded_edges.clear()
        self.new_edges.clear()
        self.sites_l.clear()
        self.sites_r.clear()
        self.edges_l.clear()
        self.edges_r.clear()
        self.convex_hull_l.clear()
        self.convex_hull_r.clear()
        self.convex_hull.clear()

class VoronoiApp(tkinter.Tk):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.queued_dataset: list[list[tuple[int, int]]] = []
        self.divide_order: list[VoronoiNode] = []
        self.merge_order: list[VoronoiNode] = []
        self.merge_tree_root: VoronoiNode | None = None
        self.sites: list[tuple[int, int]] = []

        self.merge_data = MergeView()
        # Status code for Next step button.
        # 0 = division, 1 = merge before, 2 = merge after, 3 = clear diagram
        self.merge_stage = 0

        self.resizable(False, False)
        self._create_widget()

    def _create_widget(self):
        button_frame = tkinter.Frame(self)
        button_frame.pack(anchor=tkinter.NW)
        tkinter.Button(button_frame, text="Next step", command=self.button_command_next_step).pack(side=tkinter.LEFT)
        tkinter.Button(button_frame, text="Run all steps", command=self.button_command_run_all_steps).pack(side=tkinter.LEFT)
        tkinter.Button(button_frame, text="Next dataset", command=self.button_command_next_dataset).pack(side=tkinter.LEFT)
        tkinter.Button(button_frame, text="Load dataset(s)", command=self.button_command_load_dataset).pack(side=tkinter.LEFT)
        tkinter.Button(button_frame, text="Save diagram", command=self.button_command_save_diagram).pack(side=tkinter.LEFT)
        tkinter.Button(button_frame, text="Load diagram", command=self.button_command_load_diagram).pack(side=tkinter.LEFT)
        tkinter.Button(button_frame, text="Clear", command=self.button_command_clear).pack(side=tkinter.LEFT)
        self.canvas = tkinter.Canvas(self, width=CANVAS_SIZE, height=CANVAS_SIZE)
        self.canvas.bind("<Button-1>", self.canvas_bind_clicked)
        self.canvas.pack()
        
    def _canvas_draw_diagram(self, color_dict: dict[int, tuple[str, str, str]] = {}):
        self.canvas.delete("all")

        def draw_edges(edges: Iterable[Edge | Segment], edge_color: str, endpoint_color: str):
            # ---- 邊 ----
            for e in edges:
                if isinstance(e, Edge):
                    px, py = e.pivot_point.x, e.pivot_point.y
                    dx, dy = e.slope.dx, e.slope.dy
                else:
                    px, py = e.pivot_point[0], e.pivot_point[1]
                    dx, dy = e.slope[0], e.slope[1]
                length = math.hypot(dx, dy)
                if length == 0:
                    continue
        
                # 無限端換成一個保證在畫面外的 t：
                # 端點離 pivot 至少 (pivot 到中心的距離 + MARGIN)，所以離中心至少 MARGIN
                big_t = (math.hypot(px - CANVAS_SIZE // 2, py - CANVAS_SIZE // 2) + (CANVAS_SIZE + 100)) / length
                t_lo, t_hi = e.t_range
                if math.isinf(t_lo):
                    t_lo = -big_t
                if math.isinf(t_hi):
                    t_hi = big_t
                if t_lo > t_hi:
                    continue
        
                x0, y0 = px + dx * t_lo, py + dy * t_lo
                x1, y1 = px + dx * t_hi, py + dy * t_hi
                self.canvas.create_line(float(x0), float(y0), float(x1), float(y1), fill=edge_color, width=2)
        
                # 原本就有限的端點（Voronoi 頂點）畫小圓點
                for original_t, (x, y) in ((e.t_range[0], (x0, y0)), (e.t_range[1], (x1, y1))):
                    if not math.isinf(original_t):
                        self.canvas.create_oval(float(x - 3), float(y - 3), float(x + 3), float(y + 3), fill=endpoint_color, outline="")
    
        def draw_sites(sites: Iterable[tuple[int, int]], color: str):
            # ---- sites ----
            for s in sites:
                self.canvas.create_oval(float(s[0] - 4), float(s[1] - 4), float(s[0] + 4), float(s[1] + 4), fill=color, outline="")
                self.canvas.create_text(float(s[0] + 8), float(s[1] - 8), text=f"({s[0]:g}, {s[1]:g})", anchor="sw")

        traversed = set()
        def traverse_tree_postorder(node: VoronoiNode):
            traversed.add(id(node))
            if node.left is not None:
                traverse_tree_postorder(node.left)
            if node.right is not None:
                traverse_tree_postorder(node.right)
            if node.diagram:
                edge_color = "black"
                endpoint_color = "black"
                site_color = "#59596d"
                for color_node_id, colors in color_dict.items():
                    if color_node_id in traversed:
                        edge_color, endpoint_color, site_color = colors
                draw_edges(
                    node.diagram.edges, 
                    edge_color=edge_color, 
                    endpoint_color=endpoint_color
                )
                draw_sites(
                    [ (int(s.x), int(s.y)) for s in node.diagram.sites ], 
                    color=site_color
                )
            traversed.remove(id(node))
        if self.merge_tree_root is not None:
            traverse_tree_postorder(self.merge_tree_root)

        draw_edges(
            self.merge_data.edges_l, 
            edge_color="red", 
            endpoint_color="#ac4e4e"
        )
        draw_sites(self.merge_data.sites_l, "#C40000")
        draw_edges(
            self.merge_data.edges_r, 
            edge_color="green", 
            endpoint_color="#4eac4e"
        )
        draw_sites(self.merge_data.sites_r, "#00C400")
        draw_edges(
            self.merge_data.new_edges, 
            edge_color="blue", 
            endpoint_color="blue"
        )
        draw_edges(
            self.merge_data.discarded_edges, 
            edge_color="#aaaaaa", 
            endpoint_color="#aaaaaa"
        )
        if self.merge_data.convex_hull_l:
            self.canvas.create_polygon([x for t in self.merge_data.convex_hull_l for x in t], fill="", outline="#700707", width=2, dash=(16, 2))
        if self.merge_data.convex_hull_r:
            self.canvas.create_polygon([x for t in self.merge_data.convex_hull_r for x in t], fill="", outline="#077007", width=2, dash=(16, 2))
        if self.merge_data.convex_hull:
            self.canvas.create_polygon([x for t in self.merge_data.convex_hull for x in t], fill="", outline="#070770", width=2, dash=(16, 2))

    def _canvas_point_transform(self, x, y):
        return (x, CANVAS_SIZE - y)

    def button_command_next_step(self, no_redraw = False):
        color_dict = {}

        # To prevent IndexError when there is only one site.
        if len(self.merge_order) < 1:
            self.merge_stage = 3

        if self.merge_stage == 0:
            if len(self.divide_order) > 0:
                divide_node = self.divide_order.pop(0)
                color_dict[id(divide_node.left)] = (
                    "red", "#ac4e4e", "#C40000"
                )
                color_dict[id(divide_node.right)] = (
                    "green", "#4eac4e", "#00C400"
                )
            else:
                self.merge_stage = 1
        elif self.merge_stage == 1:
            merge_node = self.merge_order[0]
            assert merge_node.left and merge_node.right
            assert merge_node.left.diagram and merge_node.right.diagram
            self.merge_data.clear()
            self.merge_data.sites_l.extend([ (int(s.x), int(s.y)) for s in merge_node.left.diagram.sites ])
            self.merge_data.sites_r.extend([ (int(s.x), int(s.y)) for s in merge_node.right.diagram.sites ])
            self.merge_data.edges_l.extend(merge_node.left.diagram.edges)
            self.merge_data.edges_r.extend(merge_node.right.diagram.edges)
            self.merge_data.convex_hull_l.extend([ (int(s.x), int(s.y)) for s in merge_node.left.diagram._construct_convex_hull() ])
            self.merge_data.convex_hull_r.extend([ (int(s.x), int(s.y)) for s in merge_node.right.diagram._construct_convex_hull() ])
            self.merge_stage = 2
        elif self.merge_stage == 2:
            # self.merge_data.clear()
            self.merge_data.convex_hull_l.clear()
            self.merge_data.convex_hull_r.clear()
            merge_node = self.merge_order.pop(0)
            assert merge_node.left and merge_node.right
            assert merge_node.left.diagram and merge_node.right.diagram
            merge_node.left.diagram.merge(merge_node.right.diagram, self.merge_data.discarded_edges, self.merge_data.new_edges)
            merge_node.diagram = merge_node.left.diagram
            self.merge_data.convex_hull.extend([ (int(s.x), int(s.y)) for s in merge_node.diagram._construct_convex_hull() ])
            merge_node.left = None
            merge_node.right = None
            self.merge_stage = 3
        else:
            self.merge_data.clear()
            if len(self.merge_order) > 0:
                self.merge_stage = 1
            
        if not no_redraw:
            self._canvas_draw_diagram(color_dict=color_dict)

    def button_command_run_all_steps(self):
        start_ts = time.time()
        while len(self.merge_order) > 0:
            self.button_command_next_step(no_redraw=True)
        self.merge_data.clear()
        self.merge_stage = 3
        self._canvas_draw_diagram()
        print(f"{time.time() - start_ts}")
        pass

    def button_command_next_dataset(self):
        if len(self.queued_dataset) == 0:
            tkinter.messagebox.showerror("No more data", "There is no queued dataset.")
            return
        self._reset_diagram(*self.queued_dataset.pop(0))

    def button_command_load_dataset(self):
        input_filename = tkinter.filedialog.askopenfilename(
            defaultextension=".txt",
            filetypes=[("Text Documents", "*.txt"), ("All Files", "*.*")],
        )
        if not input_filename:
            return
        try:
            with open(input_filename, encoding='utf-8') as input_file:
                for line in input_file:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    n_sites = int(line)
                    if n_sites == 0:
                        break
                    sites = []
                    for _ in range(n_sites):
                        x_str, y_str = next(input_file).split()
                        sites.append((int(x_str), int(y_str)))
                    self.queued_dataset.append(sites)
            tkinter.messagebox.showinfo("Loaded data successfully", f"There are {len(self.queued_dataset)} sets of data in the queue.")
        except Exception:
            tkinter.messagebox.showerror("Failed to load the dataset", traceback.format_exc())

    def button_command_save_diagram(self):
        if self.merge_tree_root is None or self.merge_tree_root.diagram is None:
            tkinter.messagebox.showerror("Merging in progress", "Please complete the merging process first.")
            return
        
        output_filename = tkinter.filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text Documents", "*.txt"), ("All Files", "*.*")],
        )
        if not output_filename:
            return
        try:
            with open(output_filename, mode='w', encoding='utf-8') as output_file:
                diagram = self.merge_tree_root.diagram
                for s in diagram.sites:
                    output_file.write(f"P {s.x} {s.y}\n")
                output_file.writelines(_edges_to_strings(diagram=diagram))
                output_file.write("\n")
        except Exception:
            tkinter.messagebox.showerror("Failed to save the diagram", traceback.format_exc())

    def button_command_load_diagram(self):
        input_filename = tkinter.filedialog.askopenfilename(
            defaultextension=".txt",
            filetypes=[("Text Documents", "*.txt"), ("All Files", "*.*")],
        )
        if not input_filename:
            return
        try:
            sites = []
            with open(input_filename, encoding='utf-8') as input_file:
                for line in input_file:
                    line = line.strip()
                    if not line or not line.startswith("P"):
                        continue
                    _, site_x_str, site_y_str = line.split()
                    sites.append((int(site_x_str), int(site_y_str)))
            if len(sites) > 0:
                self.queued_dataset.insert(0, sites)
                self.button_command_next_dataset()
                self.button_command_run_all_steps()
                # No need to redraw since button_command_run_all_steps already did that.
            else:
                tkinter.messagebox.showerror("Failed to load the diagram", "Unable to load data from this file. Please check that you've selected a diagram file, not a dataset file.")
        except Exception:
            tkinter.messagebox.showerror("Failed to load the diagram", traceback.format_exc())

    def button_command_clear(self):
        self._reset_diagram()

    def canvas_bind_clicked(self, event: tkinter.Event[tkinter.Canvas]):
        self._reset_diagram(*(self.sites + [ (int(event.x), int(event.y)) ]))
    
    def _reset_diagram(self, *new_data: tuple[int, int]):
        def tree_traverse_postorder(node: VoronoiNode, callback: Callable[[VoronoiNode], None]):
            if node.left is None and node.right is None:
                return
            if node.left is not None:
                tree_traverse_postorder(node.left, callback)
            if node.right is not None:
                tree_traverse_postorder(node.right, callback)
            callback(node)

        def tree_traverse_preorder(node: VoronoiNode, callback: Callable[[VoronoiNode], None]):
            if node.left is None and node.right is None:
                return
            callback(node)
            if node.left is not None:
                tree_traverse_preorder(node.left, callback)
            if node.right is not None:
                tree_traverse_preorder(node.right, callback)

        self.canvas.delete("all")
        self.divide_order.clear()
        self.merge_order.clear()
        self.merge_tree_root = None
        self.merge_data.clear()
        self.sites.clear()
        self.merge_stage = 0

        sites, root = Diagram.divide(*new_data)
        if root is not None:
            self.merge_tree_root = root
            self.sites = sites
            tree_traverse_postorder(root, lambda node: self.merge_order.append(node))
            tree_traverse_preorder(root, lambda node: self.divide_order.append(node))
        self._canvas_draw_diagram()

if __name__ == "__main__":
    VoronoiApp().mainloop()
