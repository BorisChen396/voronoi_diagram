from collections import namedtuple
from dataclasses import dataclass
from fractions import Fraction
import math
from typing import overload, Optional


class Vector():
    def __init__(self, dx: Fraction, dy: Fraction) -> None:
        self.dx = Fraction(dx)
        self.dy = Fraction(dy)

    def __add__(self, v: "Vector") -> "Vector":
        return Vector(self.dx + v.dx, self.dy + v.dy)

    def __sub__(self, v: "Vector") -> "Vector":
        return self + (-v)

    def __mul__(self, scalar: Fraction):
        return Vector(self.dx * scalar, self.dy * scalar)

    def __rmul__(self, scalar: Fraction):
        return Vector(self.dx * scalar, self.dy * scalar)

    def __eq__(self, v: "Vector") -> bool:
        return self.dx == v.dx and self.dy == v.dy

    def __neg__(self):
        return Vector(-self.dx, -self.dy)

    def cross(self, v: "Vector") -> Fraction:
        return self.dx * v.dy - self.dy * v.dx

    def dot(self, v: "Vector") -> Fraction:
        return self.dx * v.dx + self.dy * v.dy

    def is_parallel(self, v: "Vector") -> bool:
        return self.cross(v) == 0

class Point():
    def __init__(self, x: Fraction, y: Fraction) -> None:
        self.x = Fraction(x)
        self.y = Fraction(y)

    def __add__(self, v: Vector) -> "Point":
        return Point(self.x + v.dx, self.y + v.dy)

    @overload
    def __sub__(self, other: "Point") -> Vector:    ...

    @overload
    def __sub__(self, other: Vector) -> "Point":    ...

    def __sub__(self, other):
        if isinstance(other, Point):
            return Vector(self.x - other.x, self.y - other.y)
        elif isinstance(other, Vector):
            return self + (-other)
        return NotImplemented

    def __eq__(self, p: "Point") -> bool:
        return self.x == p.x and self.y == p.y

class SitePoint(Point):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.related_edges: list["Edge"] = []

class Edge:
    def __init__(
            self, 
            pivot_point: Point, 
            slope: Vector, 
            t_range: tuple[Fraction | float, Fraction | float], 
            sites: tuple[SitePoint, SitePoint]
    ):
        self.pivot_point = pivot_point
        self.slope = slope
        t_lo, t_hi = t_range
        assert t_lo <= t_hi
        self.t_range = (t_lo, t_hi)
        if ccw(pivot_point, pivot_point + slope, sites[0]) > 0:
            self.site_l = sites[0]
            self.site_r = sites[1]
        else:
            self.site_l = sites[1]
            self.site_r = sites[0]
        sites[0].related_edges.append(self)
        sites[1].related_edges.append(self)

    def intersect(self, pivot_point: Point, slope: Vector) -> Optional[Point]:
        t = self._intersect_get_t(pivot_point, slope)
        if t is None:
            return None

        t_lo, t_hi = self.t_range
        if not t_lo <= t <= t_hi:
            return None
        
        return self.pivot_point + self.slope * t

    def cut(self, pivot_point: Point, slope: Vector, keep_point: Point, dry_run: bool = False):
        t = self._intersect_get_t(pivot_point, slope)
        assert t is not None, f"self.slope = ({self.slope.dx}, {self.slope.dy}), slope = ({slope.dx}, {slope.dy})"
        
        side = slope.cross(keep_point - pivot_point)
        assert side != 0
        edge_dir = slope.cross(self.slope)
        t_lo, t_hi = self.t_range
        if side * edge_dir > 0:
            t_range = (max(t_lo, t), t_hi)
        else:
            t_range = (t_lo, min(t_hi, t))
        if not dry_run:
            self.t_range = t_range
        return t_range

    def self_remove(self, diagram: Optional[Diagram]):
        self.site_l.related_edges.remove(self)
        self.site_r.related_edges.remove(self)
        if diagram is not None:
            diagram.edges.remove(self)

    def _intersect_get_t(self, pivot_point: Point, slope: Vector):
        d = self.slope.cross(slope)
        if d == 0:
            return None
        return (pivot_point - self.pivot_point).cross(slope) / d

    @property
    def is_line(self):
        return math.inf in self.t_range and -math.inf in self.t_range
    
    @property
    def is_ray(self):
        return (math.inf in self.t_range) ^ (-math.inf in self.t_range)
    
    @property
    def is_segment(self):
        return math.inf not in self.t_range and -math.inf not in self.t_range

@dataclass
class Segment:
    pivot_point: tuple[Fraction, Fraction]
    slope: tuple[Fraction, Fraction]
    t_range: tuple[Fraction | float, Fraction | float]

@dataclass
class VoronoiNode:
    lo: int
    hi: int
    left: VoronoiNode | None
    right: VoronoiNode | None
    parent: VoronoiNode | None
    diagram: Diagram | None
    
class Diagram:
    def __init__(self, sites: list[SitePoint]):
        self.sites = sites
        self.edges: list[Edge] = []

    def _construct_convex_hull(self) -> list[SitePoint]:
        assert self.sites
        if len(self.sites) < 3:
            return [ min(self.sites, key=lambda s: (s.x, s.y)), max(self.sites, key=lambda s: (s.x, s.y)) ]
        all_lines = True
        for e in self.edges:
            if not e.is_line:
                all_lines = False
                break
        if all_lines:
            return [ min(self.sites, key=lambda s: (s.x, s.y)), max(self.sites, key=lambda s: (s.x, s.y)) ]

        # Find an infinite ray by examining all Voronoi edges.
        starting_ray = None
        for e in self.edges:
            if e.is_ray:
                starting_ray = e
                break
        assert starting_ray is not None

        result_sites = []
        current_ray = starting_ray
        prev_site = None
        current_site = current_ray.site_l

        while True:
            # current_site = current_ray.site_l
            # Cannot assure the order of the sites of current_ray when they are aligned vertically
            # if current_site in result_sites:
            #     current_site = current_ray.site_r
            # assert current_site not in result_sites, "current_site is cycling backwards"
            result_sites.append(current_site)

            next_ray = None
            for e in current_site.related_edges:
                if e.is_ray and e is not current_ray:
                    next_ray = e
                    break
            assert next_ray is not None

            current_ray = next_ray
            if current_ray is starting_ray:
                break

            prev_site = current_site
            current_ray = next_ray
            current_site = current_ray.site_r if current_ray.site_l is prev_site else current_ray.site_l

        return result_sites

    def merge(self, other: "Diagram", discarded_edges: list[Edge | Segment], new_edges: list[Edge]):
        hull_l = self._construct_convex_hull()
        hull_r = other._construct_convex_hull()

        # Find p_a, p_b (upper connector)
        p_a = hull_l[0]
        p_b = hull_r[0]
        while True:
            p_a_changed = False
            p_b_changed = False
            for p in hull_l:
                c = ccw(p_b, p_a, p)
                if c < 0:
                    p_a = p
                    p_a_changed = True
                elif c == 0:
                    # Find out the distances of p to p_b and p_a to p_b.
                    # Select the closest point to p_b.
                    if point_dist_square(p, p_b) < point_dist_square(p_a, p_b):
                        p_a = p
                        p_a_changed = True
            for p in hull_r:
                c = ccw(p_a, p_b, p)
                if c > 0:
                    p_b = p
                    p_b_changed = True
                elif c == 0:
                    if point_dist_square(p, p_a) < point_dist_square(p_b, p_a):
                        p_b = p
                        p_b_changed = True
            if not p_a_changed and not p_b_changed:
                break
        
        # Find p_c, p_d (lower connector)
        p_c = hull_l[0]
        p_d = hull_r[0]
        while True:
            p_c_changed = False
            p_d_changed = False
            for p in hull_l:
                c = ccw(p_d, p_c, p)
                if c > 0:
                    p_c = p
                    p_c_changed = True
                elif c == 0:
                    if point_dist_square(p, p_d) < point_dist_square(p_c, p_d):
                        p_c = p
                        p_c_changed = True
            for p in hull_r:
                c = ccw(p_c, p_d, p)
                if c < 0:
                    p_d = p
                    p_d_changed = True
                elif c == 0:
                    if point_dist_square(p, p_c) < point_dist_square(p_d, p_c):
                        p_d = p
                        p_d_changed = True
            if not p_c_changed and not p_d_changed:
                break

        CandidateData = namedtuple('CandidateData', ['t', 'intersect', 'edge', 'site', 'next_site'])
        p_x = p_a
        p_y = p_b
        visited_edges = []
        previous_intersect = None
        self.sites += other.sites
        self.edges += other.edges
        chain_sites = {}
        while True:
            chain_sites[id(p_x)] = p_x
            chain_sites[id(p_y)] = p_y

            # Find the next ray to cut
            selected_candidate: CandidateData | None = None
            bisector_pivot, bisector_slope = find_perpendicular_bisector(p_x, p_y)
            previous_t = None
            if previous_intersect is not None:
                previous_t = bisector_slope.dot(previous_intersect - bisector_pivot) / bisector_slope.dot(bisector_slope)
            # O(deg(p_x) + deg(p_y)), worst case O(n)
            for site in (p_x, p_y):
                for e in site.related_edges:
                    if e in visited_edges:
                        continue
                    intersect = e.intersect(bisector_pivot, bisector_slope)
                    if intersect is None:
                        continue
                    candidate = CandidateData(
                        t = bisector_slope.dot(intersect - bisector_pivot) / bisector_slope.dot(bisector_slope),
                        intersect = intersect,
                        edge = e,
                        site = site,
                        next_site = e.site_l if e.site_l is not site else e.site_r
                    )
                    if previous_t is None or candidate.t <= previous_t:
                        if selected_candidate is None or candidate.t > selected_candidate.t:
                            # Try to cut the ray and see if it will be truncated
                            t_range = e.cut(bisector_pivot, bisector_slope, site, dry_run=True)
                            if t_range != e.t_range:
                                selected_candidate = candidate

            # Cannot find any ray
            if selected_candidate is None or p_x is p_c and p_y is p_d:
                termination_edge = Edge(
                    pivot_point = bisector_pivot,
                    slope = bisector_slope,
                    t_range = (
                        -math.inf, 
                        previous_t if previous_t is not None else math.inf
                    ),
                    sites = (p_x, p_y)
                )
                new_edges.append(termination_edge)
                self.edges.append(termination_edge)
                break

            # Cut the ray
            truncated_segment = Segment(
                pivot_point=(selected_candidate.edge.pivot_point.x, selected_candidate.edge.pivot_point.y),
                slope=(selected_candidate.edge.slope.dx, selected_candidate.edge.slope.dy),
                t_range=selected_candidate.edge.t_range,
            )
            t_range = selected_candidate.edge.cut(bisector_pivot, bisector_slope, selected_candidate.site)
            if t_range[0] >= t_range[1]:
                # The ray has nothing left, remove it
                selected_candidate.edge.self_remove(diagram = self)
                discarded_edges.append(truncated_segment)
            elif t_range[0] > truncated_segment.t_range[0]:
                truncated_segment.t_range = (truncated_segment.t_range[0], t_range[0])
                discarded_edges.append(truncated_segment)
            elif t_range[1] < truncated_segment.t_range[1]:
                truncated_segment.t_range = (t_range[1], truncated_segment.t_range[1])
                discarded_edges.append(truncated_segment)

            if previous_t is None or selected_candidate.t != previous_t:
                visited_edges.clear()

            # create the new edge
            new_edge = Edge(
                pivot_point = bisector_pivot,
                slope = bisector_slope,
                t_range = (
                    selected_candidate.t, 
                    previous_t if previous_t is not None else math.inf
                ),
                sites = (p_x, p_y)
            )
            new_edges.append(new_edge)
            self.edges.append(new_edge)
            visited_edges.append(selected_candidate.edge)
            visited_edges.append(new_edge)

            if selected_candidate.site is p_x:
                p_x = selected_candidate.next_site
            else:
                p_y = selected_candidate.next_site
            previous_intersect = selected_candidate.intersect

        # Discard useless edges
        # O(|candidates| * n)
        candidates = {}
        for s in chain_sites.values():
            for e in s.related_edges:
                candidates[id(e)] = e
        for e in new_edges:
            candidates.pop(id(e), None)
        for e in candidates.values():
            if isinstance(e.t_range[0], Fraction):
                p = e.pivot_point + e.slope * e.t_range[0]
            elif isinstance(e.t_range[1], Fraction):
                p = e.pivot_point + e.slope * e.t_range[1]
            else:
                p = e.pivot_point + e.slope
            d_site_l = point_dist_square(p, e.site_l)
            for s in self.sites:
                if point_dist_square(p, s) < d_site_l:
                    discarded_edges.append(e)
                    e.self_remove(diagram=self)
                    break

    # @staticmethod
    # def create(*sites: SitePoint) -> "Diagram":
    #     if len(sites) == 0:
    #         return Diagram([])
    #     ordered_uniq_sites = []
    #     for s in sorted(sites, key=lambda s: (s.x, s.y)):
    #         if s not in ordered_uniq_sites:
    #             ordered_uniq_sites.append(s)

    #     def build(lo: int, hi: int) -> "Diagram":
    #         if hi - lo == 1:
    #             return Diagram([ordered_uniq_sites[lo]])
    #         mid = (lo + hi) // 2
    #         d = build(lo, mid)
    #         d += build(mid, hi)
    #         return d

    #     return build(0, len(ordered_uniq_sites))
    
    # @staticmethod
    # def sites_to_indivisual_diagrams(*sites: tuple[int, int]):
    #     ordered_uniq_sites = sorted(set(sites), key=lambda s: (s[0], s[1]))
    #     return [ Diagram([SitePoint(x, y)]) for x, y in ordered_uniq_sites ]

    # @staticmethod
    # def run_one_merge(diagrams: list[Diagram]):
    #     if len(diagrams) < 2:
    #         return diagrams.pop(0) if len(diagrams) > 0 else None
    #     diagram_1 = diagrams.pop(0)
    #     diagram_2 = diagrams.pop(0)
    #     diagram_1 += diagram_2
    #     return diagram_1

    # @staticmethod
    # def run_all_merges(current_round: list[Diagram], next_round: list[Diagram]):
    #     while True:
    #         if len(current_round) == 0:
    #             if len(next_round) <= 1:
    #                 break
    #             current_round.extend(next_round)
    #             next_round.clear()
    #         while True:
    #             d = Diagram.run_one_merge(current_round)
    #             if d is None:
    #                 break
    #             next_round.append(d)

    @staticmethod
    def divide(*sites: tuple[int, int]):
        
        if len(sites) == 0:
            return [], None
        
        ordered_uniq_sites = sorted(set(sites), key=lambda s: (s[0], s[1]))

        def build(lo: int, hi: int, parent: VoronoiNode | None):
            if hi - lo == 1:
                return VoronoiNode(
                    lo = lo,
                    hi = hi,
                    left = None,
                    right = None,
                    parent = parent,
                    diagram = Diagram([SitePoint(*ordered_uniq_sites[lo])])
                )
            mid = (lo + hi) // 2
            node = VoronoiNode(
                lo = lo,
                hi = hi,
                left = None,
                right = None,
                parent = parent,
                diagram = None
            )
            node.left = build(lo, mid, node)
            node.right = build(mid, hi, node)
            return node

        return ordered_uniq_sites, build(0, len(ordered_uniq_sites), None)

# Returns > 0 if counter-clockwise, < 0 if clockwise, 0 if collinear
def ccw(p_a: Point, p_b: Point, p_c: Point):
    return (p_b - p_a).cross(p_c - p_a)

def find_perpendicular_bisector(p_1: Point, p_2: Point):
    return (
        Point((p_1.x + p_2.x) / 2, (p_1.y + p_2.y) / 2), # pivot
        Vector(p_1.y - p_2.y, p_2.x - p_1.x)              # slope
    )

def point_dist_square(p_1: Point, p_2: Point):
    v = p_1 - p_2
    return v.dx ** 2 + v.dy ** 2