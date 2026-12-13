# Library Checker performance comparison

This table is a rough guide to the speed of the Rust that py2fastrust generates.
It compares Python solutions to 236 [Library Checker](https://judge.yosupo.jp/) problems,
converted by py2fastrust, with handwritten Rust that uses the same algorithm and
the same data structures as the Python solution.

Measured on 2026-12-13 with py2fastrust commit `584ee10`, `rustc 1.99.1 (58cf8f9c3 2026-10-13)`,
on an Intel(R) Core(TM) Ultra 5 225 (Linux, WSL2).

## Summary

- Problems measured on every official case: 235 of 236.
- Median ratio (converted / handwritten): 1.93×.
- Within 1.1×: 20; within 1.5×: 66; within 2×: 124; over 2×: 111.
- Within the target ratio below: 65 of 235.

| Converted max time | Target ratio | Problems | Within target |
|---|---:|---:|---:|
| under 100 ms | 2.0× | 41 | 31 |
| 100 ms to 1 s | 1.5× | 129 | 30 |
| over 1 s | 1.1× | 65 | 4 |

## Method

- Cases: every official test case listed in the problem's `info.toml`, generated from
  [library-checker-problems](https://github.com/yosupo06/library-checker-problems).
  Both programs must be accepted by the official checker on every case.
- Each case runs 3 times per program, alternating the order. A case's time is the median of
  its runs; a problem's time is the maximum over its cases. Times are wall-clock and include
  process start-up, input and output.
- Both Rust programs are built with `rustc --edition=2021 -O`. The converted program uses
  the options its source needs (`--int i64` or `--int bigint`, `--arith python`).
- The Python solutions are fixed: the same source files (by SHA-256) are converted by every
  py2fastrust version. They are not rewritten to suit the converter.
- The handwritten Rust follows the Python solution's algorithm. It is not the fastest known
  solution, so a ratio near 1× means "as fast as a direct port", not "as fast as the best C++".
- The Python solutions and the handwritten Rust are not part of this repository.
- A single run on one machine; ratios for very short runs (a few milliseconds) mostly reflect
  start-up and are noisy.

## Results

Times are in milliseconds. "Target" is 2× under 100 ms, 1.5× up to 1 s and 1.1× above.

### Sample

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [aplusb](https://judge.yosupo.jp/problem/aplusb) | 12 | 0.6 | 0.7 | 0.94× | yes |
| [many_aplusb](https://judge.yosupo.jp/problem/many_aplusb) | 9 | 250.9 | 77.0 | 3.26× | no |
| [many_aplusb_128bit](https://judge.yosupo.jp/problem/many_aplusb_128bit) | 10 | 171.7 | 106.2 | 1.62× | no |

### Data Structure

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [associative_array](https://judge.yosupo.jp/problem/associative_array) | 20 | 203.3 | 101.6 | 2.00× | no |
| [predecessor_problem](https://judge.yosupo.jp/problem/predecessor_problem) | 22 | 343.6 | 81.6 | 4.21× | no |
| [ordered_set](https://judge.yosupo.jp/problem/ordered_set) | 37 | 494.9 | 149.9 | 3.30× | no |
| [double_ended_priority_queue](https://judge.yosupo.jp/problem/double_ended_priority_queue) | 18 | 266.8 | 139.3 | 1.92× | no |
| [unionfind](https://judge.yosupo.jp/problem/unionfind) | 18 | 35.4 | 9.8 | 3.63× | no |
| [unionfind_with_potential](https://judge.yosupo.jp/problem/unionfind_with_potential) | 18 | 129.9 | 12.2 | 10.62× | no |
| [unionfind_with_potential_non_commutative_group](https://judge.yosupo.jp/problem/unionfind_with_potential_non_commutative_group) | 18 | 248.1 | 27.1 | 9.14× | no |
| [range_parallel_unionfind](https://judge.yosupo.jp/problem/range_parallel_unionfind) | 29 | 832.4 | 620.7 | 1.34× | yes |
| [static_range_sum](https://judge.yosupo.jp/problem/static_range_sum) | 11 | 137.2 | 37.8 | 3.63× | no |
| [staticrmq](https://judge.yosupo.jp/problem/staticrmq) | 27 | 206.2 | 76.1 | 2.71× | no |
| [point_add_range_sum](https://judge.yosupo.jp/problem/point_add_range_sum) | 21 | 111.0 | 50.5 | 2.20× | no |
| [point_set_range_composite](https://judge.yosupo.jp/problem/point_set_range_composite) | 16 | 491.1 | 110.9 | 4.43× | no |
| [point_set_range_composite_large_array](https://judge.yosupo.jp/problem/point_set_range_composite_large_array) | 25 | 321.2 | 183.2 | 1.75× | no |
| [range_affine_point_get](https://judge.yosupo.jp/problem/range_affine_point_get) | 19 | 478.7 | 253.1 | 1.89× | no |
| [range_affine_range_sum](https://judge.yosupo.jp/problem/range_affine_range_sum) | 19 | 650.3 | 314.1 | 2.07× | no |
| [range_affine_range_sum_large_array](https://judge.yosupo.jp/problem/range_affine_range_sum_large_array) | 31 | 145.6 | 75.3 | 1.93× | no |
| [persistent_range_affine_range_sum](https://judge.yosupo.jp/problem/persistent_range_affine_range_sum) | 26 | 459.7 | 215.1 | 2.14× | no |
| [range_set_range_composite](https://judge.yosupo.jp/problem/range_set_range_composite) | 23 | 1106.6 | 434.3 | 2.55× | no |
| [range_chmin_chmax_add_range_sum](https://judge.yosupo.jp/problem/range_chmin_chmax_add_range_sum) | 33 | 1212.2 | 260.1 | 4.66× | no |
| [range_kth_smallest](https://judge.yosupo.jp/problem/range_kth_smallest) | 24 | 300.6 | 108.1 | 2.78× | no |
| [point_set_range_sort_range_composite](https://judge.yosupo.jp/problem/point_set_range_sort_range_composite) | 23 | 1688.2 | 341.1 | 4.95× | no |
| [range_reverse_range_sum](https://judge.yosupo.jp/problem/range_reverse_range_sum) | 20 | 1033.0 | 239.2 | 4.32× | no |
| [dynamic_sequence_range_affine_range_sum](https://judge.yosupo.jp/problem/dynamic_sequence_range_affine_range_sum) | 33 | 1455.3 | 1159.4 | 1.26× | no |
| [range_linear_add_range_min](https://judge.yosupo.jp/problem/range_linear_add_range_min) | 28 | 1330.5 | 382.4 | 3.48× | no |
| [set_xor_min](https://judge.yosupo.jp/problem/set_xor_min) | 12 | 728.3 | 302.6 | 2.41× | no |
| [line_add_get_min](https://judge.yosupo.jp/problem/line_add_get_min) | 15 | 223.2 | 89.5 | 2.49× | no |
| [segment_add_get_min](https://judge.yosupo.jp/problem/segment_add_get_min) | 13 | 508.6 | 156.1 | 3.26× | no |
| [queue_operate_all_composite](https://judge.yosupo.jp/problem/queue_operate_all_composite) | 19 | 79.4 | 29.5 | 2.69× | no |
| [deque_operate_all_composite](https://judge.yosupo.jp/problem/deque_operate_all_composite) | 16 | 78.8 | 29.0 | 2.72× | no |
| [static_range_frequency](https://judge.yosupo.jp/problem/static_range_frequency) | 11 | 417.6 | 153.9 | 2.71× | no |
| [static_range_count_distinct](https://judge.yosupo.jp/problem/static_range_count_distinct) | 11 | 704.1 | 247.8 | 2.84× | no |
| [static_range_mode_query](https://judge.yosupo.jp/problem/static_range_mode_query) | 11 | 353.7 | 127.4 | 2.78× | no |
| [static_range_lis_query](https://judge.yosupo.jp/problem/static_range_lis_query) | 15 | 819.1 | 486.7 | 1.68× | no |
| [static_range_inversions_query](https://judge.yosupo.jp/problem/static_range_inversions_query) | 13 | 1478.1 | 463.3 | 3.19× | no |
| [point_set_range_frequency](https://judge.yosupo.jp/problem/point_set_range_frequency) | 25 | 224.5 | 77.4 | 2.90× | no |
| [rectangle_sum](https://judge.yosupo.jp/problem/rectangle_sum) | 14 | 292.7 | 88.7 | 3.30× | no |
| [point_add_rectangle_sum](https://judge.yosupo.jp/problem/point_add_rectangle_sum) | 18 | 297.6 | 102.8 | 2.90× | no |
| [rectangle_add_point_get](https://judge.yosupo.jp/problem/rectangle_add_point_get) | 19 | 321.1 | 110.0 | 2.92× | no |
| [static_rectangle_add_rectangle_sum](https://judge.yosupo.jp/problem/static_rectangle_add_rectangle_sum) | 13 | 1078.0 | 427.0 | 2.52× | no |
| [dynamic_point_set_rectangle_affine_rectangle_sum](https://judge.yosupo.jp/problem/dynamic_point_set_rectangle_affine_rectangle_sum) | 25 | 4152.8 | 2218.8 | 1.87× | no |
| [area_of_union_of_rectangles](https://judge.yosupo.jp/problem/area_of_union_of_rectangles) | 21 | 1756.2 | 1081.5 | 1.62× | no |
| [persistent_queue](https://judge.yosupo.jp/problem/persistent_queue) | 14 | 280.1 | 198.5 | 1.41× | yes |
| [persistent_unionfind](https://judge.yosupo.jp/problem/persistent_unionfind) | 14 | 37.5 | 30.9 | 1.22× | yes |

### Graph

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [cycle_detection](https://judge.yosupo.jp/problem/cycle_detection) | 35 | 212.2 | 220.9 | 0.96× | yes |
| [cycle_detection_undirected](https://judge.yosupo.jp/problem/cycle_detection_undirected) | 27 | 232.4 | 203.2 | 1.14× | yes |
| [shortest_path](https://judge.yosupo.jp/problem/shortest_path) | 29 | 223.5 | 231.1 | 0.97× | yes |
| [scc](https://judge.yosupo.jp/problem/scc) | 12 | 207.3 | 111.6 | 1.86× | no |
| [incremental_scc](https://judge.yosupo.jp/problem/incremental_scc) | 23 | 2004.2 | 427.5 | 4.69× | no |
| [k_shortest_walk](https://judge.yosupo.jp/problem/k_shortest_walk) | 26 | 1050.6 | 215.5 | 4.88× | no |
| [two_edge_connected_components](https://judge.yosupo.jp/problem/two_edge_connected_components) | 21 | 161.2 | 74.8 | 2.16× | no |
| [three_edge_connected_components](https://judge.yosupo.jp/problem/three_edge_connected_components) | 20 | 168.6 | 59.7 | 2.82× | no |
| [biconnected_components](https://judge.yosupo.jp/problem/biconnected_components) | 22 | 479.7 | 234.3 | 2.05× | no |
| [connected_components_of_complement_graph](https://judge.yosupo.jp/problem/connected_components_of_complement_graph) | 25 | 306.3 | 110.2 | 2.78× | no |
| [eulerian_trail_directed](https://judge.yosupo.jp/problem/eulerian_trail_directed) | 27 | 93.0 | 44.8 | 2.07× | no |
| [eulerian_trail_undirected](https://judge.yosupo.jp/problem/eulerian_trail_undirected) | 27 | 112.5 | 49.0 | 2.30× | no |
| [st_numbering](https://judge.yosupo.jp/problem/st_numbering) | 28 | 280.7 | 64.4 | 4.36× | no |
| [min_cost_b_flow](https://judge.yosupo.jp/problem/min_cost_b_flow) | 54 | 27.7 | 8.2 | 3.37× | no |
| [bipartitematching](https://judge.yosupo.jp/problem/bipartitematching) | 44 | 1313.8 | 283.1 | 4.64× | no |
| [general_matching](https://judge.yosupo.jp/problem/general_matching) | 12 | 15.5 | 4.0 | 3.82× | no |
| [general_weighted_matching](https://judge.yosupo.jp/problem/general_weighted_matching) | 24 | 657.7 | 278.2 | 2.36× | no |
| [bipartite_edge_coloring](https://judge.yosupo.jp/problem/bipartite_edge_coloring) | 26 | 264.2 | 98.1 | 2.69× | no |
| [assignment](https://judge.yosupo.jp/problem/assignment) | 14 | 1313.8 | 113.1 | 11.62× | no |
| [minimum_spanning_tree](https://judge.yosupo.jp/problem/minimum_spanning_tree) | 31 | 84.8 | 59.8 | 1.42× | yes |
| [directedmst](https://judge.yosupo.jp/problem/directedmst) | 12 | 244.7 | 46.6 | 5.25× | no |
| [minimum_diameter_spanning_tree](https://judge.yosupo.jp/problem/minimum_diameter_spanning_tree) | 25 | 394.1 | 202.6 | 1.94× | no |
| [dominatortree](https://judge.yosupo.jp/problem/dominatortree) | 13 | 173.4 | 51.0 | 3.40× | no |
| [maximum_independent_set](https://judge.yosupo.jp/problem/maximum_independent_set) | 16 | 2.8 | 1.8 | 1.57× | yes |
| [chromatic_number](https://judge.yosupo.jp/problem/chromatic_number) | 26 | 1409.0 | 172.5 | 8.17× | no |
| [chromatic_polynomial](https://judge.yosupo.jp/problem/chromatic_polynomial) | 34 | 2195.2 | 2066.2 | 1.06× | yes |
| [enumerate_triangles](https://judge.yosupo.jp/problem/enumerate_triangles) | 17 | 60.8 | 42.2 | 1.44× | yes |
| [enumerate_cliques](https://judge.yosupo.jp/problem/enumerate_cliques) | 23 | 3.5 | 2.1 | 1.67× | yes |
| [counting_c4](https://judge.yosupo.jp/problem/counting_c4) | 29 | 1560.7 | 532.2 | 2.93× | no |
| [tree_decomposition_width_2](https://judge.yosupo.jp/problem/tree_decomposition_width_2) | 24 | 1355.6 | 514.5 | 2.63× | no |
| [global_minimum_cut_of_dynamic_star_augmented_graph](https://judge.yosupo.jp/problem/global_minimum_cut_of_dynamic_star_augmented_graph) | 21 | 1324.7 | 726.3 | 1.82× | no |
| [chordal_graph_recognition](https://judge.yosupo.jp/problem/chordal_graph_recognition) | 22 | 245.6 | 76.4 | 3.21× | no |
| [dynamic_graph_vertex_add_component_sum](https://judge.yosupo.jp/problem/dynamic_graph_vertex_add_component_sum) | 19 | 677.2 | 170.3 | 3.98× | no |
| [counting_eulerian_circuits](https://judge.yosupo.jp/problem/counting_eulerian_circuits) | 16 | 264.7 | 46.5 | 5.70× | no |
| [counting_spanning_tree_undirected](https://judge.yosupo.jp/problem/counting_spanning_tree_undirected) | 22 | 290.3 | 67.1 | 4.33× | no |
| [counting_spanning_tree_directed](https://judge.yosupo.jp/problem/counting_spanning_tree_directed) | 22 | 264.6 | 66.5 | 3.98× | no |

### Tree

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [tree_diameter](https://judge.yosupo.jp/problem/tree_diameter) | 16 | 439.6 | 233.9 | 1.88× | no |
| [lca](https://judge.yosupo.jp/problem/lca) | 25 | 949.1 | 766.5 | 1.24× | yes |
| [jump_on_tree](https://judge.yosupo.jp/problem/jump_on_tree) | 21 | 1496.2 | 1770.4 | 0.85× | yes |
| [frequency_table_of_tree_distance](https://judge.yosupo.jp/problem/frequency_table_of_tree_distance) | 20 | 4412.3 | 3004.4 | 1.47× | no |
| [rooted_tree_isomorphism_classification](https://judge.yosupo.jp/problem/rooted_tree_isomorphism_classification) | 17 | 264.1 | 165.1 | 1.60× | no |
| [tree_path_composite_sum](https://judge.yosupo.jp/problem/tree_path_composite_sum) | 16 | 104.2 | 85.3 | 1.22× | yes |
| [vertex_add_path_sum](https://judge.yosupo.jp/problem/vertex_add_path_sum) | 19 | 926.0 | 401.6 | 2.31× | no |
| [vertex_set_path_composite](https://judge.yosupo.jp/problem/vertex_set_path_composite) | 20 | 615.2 | 273.1 | 2.25× | no |
| [vertex_add_subtree_sum](https://judge.yosupo.jp/problem/vertex_add_subtree_sum) | 16 | 309.8 | 147.1 | 2.11× | no |
| [vertex_add_range_contour_sum_on_tree](https://judge.yosupo.jp/problem/vertex_add_range_contour_sum_on_tree) | 36 | 1691.0 | 667.6 | 2.53× | no |
| [vertex_get_range_contour_add_on_tree](https://judge.yosupo.jp/problem/vertex_get_range_contour_add_on_tree) | 46 | 632.2 | 284.7 | 2.22× | no |
| [point_set_tree_path_composite_sum_fixed_root](https://judge.yosupo.jp/problem/point_set_tree_path_composite_sum_fixed_root) | 26 | 1304.9 | 592.4 | 2.20× | no |
| [point_set_tree_path_composite_sum](https://judge.yosupo.jp/problem/point_set_tree_path_composite_sum) | 26 | 2247.9 | 1164.8 | 1.93× | no |
| [dynamic_tree_vertex_add_path_sum](https://judge.yosupo.jp/problem/dynamic_tree_vertex_add_path_sum) | 15 | 2252.1 | 302.3 | 7.45× | no |
| [dynamic_tree_vertex_set_path_composite](https://judge.yosupo.jp/problem/dynamic_tree_vertex_set_path_composite) | 23 | 2043.2 | 474.2 | 4.31× | no |
| [dynamic_tree_vertex_add_subtree_sum](https://judge.yosupo.jp/problem/dynamic_tree_vertex_add_subtree_sum) | 18 | 1354.7 | 387.9 | 3.49× | no |
| [dynamic_tree_subtree_add_subtree_sum](https://judge.yosupo.jp/problem/dynamic_tree_subtree_add_subtree_sum) | 18 | 1167.2 | 513.7 | 2.27× | no |
| [cartesian_tree](https://judge.yosupo.jp/problem/cartesian_tree) | 25 | 44.7 | 39.1 | 1.14× | yes |
| [common_interval_decomposition_tree](https://judge.yosupo.jp/problem/common_interval_decomposition_tree) | 30 | 882.9 | 293.4 | 3.01× | no |
| [rooted_tree_topological_order_with_minimum_inversions](https://judge.yosupo.jp/problem/rooted_tree_topological_order_with_minimum_inversions) | 30 | 112.6 | 108.7 | 1.04× | yes |

### Convolution

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [convolution_mod](https://judge.yosupo.jp/problem/convolution_mod) | 53 | 147.7 | 98.7 | 1.50× | yes |
| [convolution_mod_1000000007](https://judge.yosupo.jp/problem/convolution_mod_1000000007) | 48 | 723.2 | 237.2 | 3.05× | no |
| [convolution_mod_2_64](https://judge.yosupo.jp/problem/convolution_mod_2_64) | 44 | 1196.8 | 424.4 | 2.82× | no |
| [convolution_mod_large](https://judge.yosupo.jp/problem/convolution_mod_large) | 54 | 9036.2 | 5692.4 | 1.59× | no |
| [bitwise_and_convolution](https://judge.yosupo.jp/problem/bitwise_and_convolution) | 13 | 99.2 | 80.1 | 1.24× | yes |
| [bitwise_xor_convolution](https://judge.yosupo.jp/problem/bitwise_xor_convolution) | 13 | 137.0 | 93.6 | 1.46× | yes |
| [gcd_convolution](https://judge.yosupo.jp/problem/gcd_convolution) | 29 | 254.4 | 190.7 | 1.33× | yes |
| [lcm_convolution](https://judge.yosupo.jp/problem/lcm_convolution) | 29 | 236.6 | 164.0 | 1.44× | yes |
| [multivariate_convolution](https://judge.yosupo.jp/problem/multivariate_convolution) | 17 | 1515.5 | 822.0 | 1.84× | no |
| [multivariate_convolution_cyclic](https://judge.yosupo.jp/problem/multivariate_convolution_cyclic) | 24 | 1130.7 | 671.6 | 1.68× | no |
| [mul_modp_convolution](https://judge.yosupo.jp/problem/mul_modp_convolution) | 40 | 150.0 | 91.9 | 1.63× | no |
| [mul_mod2n_convolution](https://judge.yosupo.jp/problem/mul_mod2n_convolution) | 47 | 562.5 | 274.5 | 2.05× | no |
| [min_plus_convolution_convex_arbitrary](https://judge.yosupo.jp/problem/min_plus_convolution_convex_arbitrary) | 41 | 45.4 | 39.5 | 1.15× | yes |
| [min_plus_convolution_convex_convex](https://judge.yosupo.jp/problem/min_plus_convolution_convex_convex) | 34 | 34.4 | 32.2 | 1.07× | yes |
| [min_plus_convolution_concave_arbitrary](https://judge.yosupo.jp/problem/min_plus_convolution_concave_arbitrary) | 41 | 256.0 | 148.5 | 1.72× | no |

### Number Theory

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [enumerate_quotients](https://judge.yosupo.jp/problem/enumerate_quotients) | 26 | 60.1 | 43.2 | 1.39× | yes |
| [primality_test](https://judge.yosupo.jp/problem/primality_test) | 13 | 321.1 | 277.1 | 1.16× | yes |
| [counting_primes](https://judge.yosupo.jp/problem/counting_primes) | 31 | 66.0 | 20.6 | 3.21× | no |
| [enumerate_primes](https://judge.yosupo.jp/problem/enumerate_primes) | 10 | 3169.1 | 1940.8 | 1.63× | no |
| [factorize](https://judge.yosupo.jp/problem/factorize) | 31 | 143.9 | 58.2 | 2.47× | no |
| [primitive_root](https://judge.yosupo.jp/problem/primitive_root) | 14 | 5.4 | 2.6 | 2.05× | no |
| [sum_of_floor_of_linear](https://judge.yosupo.jp/problem/sum_of_floor_of_linear) | 11 | 50.4 | 43.4 | 1.16× | yes |
| [min_of_mod_of_linear](https://judge.yosupo.jp/problem/min_of_mod_of_linear) | 17 | 63.6 | 46.5 | 1.37× | yes |
| [rational_approximation](https://judge.yosupo.jp/problem/rational_approximation) | 28 | 79.1 | 69.7 | 1.13× | yes |
| [stern_brocot_tree](https://judge.yosupo.jp/problem/stern_brocot_tree) | 18 | 215.9 | 52.0 | 4.15× | no |
| [counting_squarefrees](https://judge.yosupo.jp/problem/counting_squarefrees) | 25 | 1410.9 | 631.0 | 2.24× | no |
| [sum_of_totient_function](https://judge.yosupo.jp/problem/sum_of_totient_function) | 48 | 202.2 | 186.5 | 1.08× | yes |
| [sum_of_multiplicative_function_large](https://judge.yosupo.jp/problem/sum_of_multiplicative_function_large) | 20 | 14879.8 | 11868.1 | 1.25× | no |
| [bernoulli_number](https://judge.yosupo.jp/problem/bernoulli_number) | 11 | 411.2 | 216.5 | 1.90× | no |
| [sqrt_mod](https://judge.yosupo.jp/problem/sqrt_mod) | 13 | 70.9 | 76.1 | 0.93× | yes |
| [kth_root_mod](https://judge.yosupo.jp/problem/kth_root_mod) | 22 | 19.9 | 21.1 | 0.94× | yes |
| [kth_root_integer](https://judge.yosupo.jp/problem/kth_root_integer) | 15 | 244.9 | 137.1 | 1.79× | no |
| [discrete_logarithm_mod](https://judge.yosupo.jp/problem/discrete_logarithm_mod) | 20 | 106.3 | 123.7 | 0.86× | yes |
| [tetration_mod](https://judge.yosupo.jp/problem/tetration_mod) | 19 | 3.9 | 3.9 | 1.00× | yes |
| [gcd_of_gaussian_integers](https://judge.yosupo.jp/problem/gcd_of_gaussian_integers) | 12 | 62.3 | 42.6 | 1.46× | yes |
| [two_square_sum](https://judge.yosupo.jp/problem/two_square_sum) | 38 | 140.2 | 58.1 | 2.41× | no |
| [nim_product_64](https://judge.yosupo.jp/problem/nim_product_64) | 10 | 398.2 | 125.9 | 3.16× | no |

### Polynomial

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [inv_of_formal_power_series](https://judge.yosupo.jp/problem/inv_of_formal_power_series) | 25 | 421.2 | 225.0 | 1.87× | no |
| [exp_of_formal_power_series](https://judge.yosupo.jp/problem/exp_of_formal_power_series) | 26 | 1055.5 | 560.1 | 1.88× | no |
| [log_of_formal_power_series](https://judge.yosupo.jp/problem/log_of_formal_power_series) | 25 | 539.3 | 290.2 | 1.86× | no |
| [pow_of_formal_power_series](https://judge.yosupo.jp/problem/pow_of_formal_power_series) | 37 | 2531.9 | 832.4 | 3.04× | no |
| [sqrt_of_formal_power_series](https://judge.yosupo.jp/problem/sqrt_of_formal_power_series) | 35 | 857.5 | 456.5 | 1.88× | no |
| [composition_of_formal_power_series](https://judge.yosupo.jp/problem/composition_of_formal_power_series) | 27 | 795.1 | 206.3 | 3.85× | no |
| [compositional_inverse_of_formal_power_series](https://judge.yosupo.jp/problem/compositional_inverse_of_formal_power_series) | 23 | 3014.2 | 878.2 | 3.43× | no |
| [inv_of_formal_power_series_sparse](https://judge.yosupo.jp/problem/inv_of_formal_power_series_sparse) | 24 | 31.7 | 37.6 | 0.84× | yes |
| [exp_of_formal_power_series_sparse](https://judge.yosupo.jp/problem/exp_of_formal_power_series_sparse) | 25 | 45.5 | 36.1 | 1.26× | yes |
| [log_of_formal_power_series_sparse](https://judge.yosupo.jp/problem/log_of_formal_power_series_sparse) | 24 | 53.1 | 44.2 | 1.20× | yes |
| [pow_of_formal_power_series_sparse](https://judge.yosupo.jp/problem/pow_of_formal_power_series_sparse) | 35 | 61.2 | 44.5 | 1.38× | yes |
| [sqrt_of_formal_power_series_sparse](https://judge.yosupo.jp/problem/sqrt_of_formal_power_series_sparse) | 45 | 1780.5 | 961.9 | 1.85× | no |
| [product_of_polynomial_sequence](https://judge.yosupo.jp/problem/product_of_polynomial_sequence) | 27 | 1284.3 | 559.2 | 2.30× | no |
| [multipoint_evaluation](https://judge.yosupo.jp/problem/multipoint_evaluation) | 11 | 1509.3 | 693.3 | 2.18× | no |
| [multipoint_evaluation_on_geometric_sequence](https://judge.yosupo.jp/problem/multipoint_evaluation_on_geometric_sequence) | 25 | 271.3 | 149.2 | 1.82× | no |
| [polynomial_interpolation](https://judge.yosupo.jp/problem/polynomial_interpolation) | 9 | 2003.2 | 932.4 | 2.15× | no |
| [polynomial_interpolation_on_geometric_sequence](https://judge.yosupo.jp/problem/polynomial_interpolation_on_geometric_sequence) | 28 | 392.5 | 235.2 | 1.67× | no |
| [polynomial_taylor_shift](https://judge.yosupo.jp/problem/polynomial_taylor_shift) | 38 | 142.8 | 83.9 | 1.70× | no |
| [shift_of_sampling_points_of_polynomial](https://judge.yosupo.jp/problem/shift_of_sampling_points_of_polynomial) | 32 | 288.4 | 243.2 | 1.19× | yes |
| [division_of_polynomials](https://judge.yosupo.jp/problem/division_of_polynomials) | 35 | 476.6 | 257.6 | 1.85× | no |
| [inv_of_polynomials](https://judge.yosupo.jp/problem/inv_of_polynomials) | 18 | 1392.7 | 568.9 | 2.45× | no |
| [factorization_of_polynomials](https://judge.yosupo.jp/problem/factorization_of_polynomials) | 67 | 584.0 | 1250.7 | 0.47× | yes |
| [conversion_from_monomial_basis_to_newton_basis](https://judge.yosupo.jp/problem/conversion_from_monomial_basis_to_newton_basis) | 15 | 537.2 | 269.9 | 1.99× | no |
| [polynomial_root_finding](https://judge.yosupo.jp/problem/polynomial_root_finding) | 36 | 1050.4 | 375.3 | 2.80× | no |
| [composition_of_formal_power_series_large](https://judge.yosupo.jp/problem/composition_of_formal_power_series_large) | 32 | 4192.1 | 2049.9 | 2.05× | no |
| [compositional_inverse_of_formal_power_series_large](https://judge.yosupo.jp/problem/compositional_inverse_of_formal_power_series_large) | 28 | 3904.3 | 2191.2 | 1.78× | no |

### Set Power Series

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [subset_convolution](https://judge.yosupo.jp/problem/subset_convolution) | 11 | 1724.9 | 1741.6 | 0.99× | yes |
| [power_projection_of_set_power_series](https://judge.yosupo.jp/problem/power_projection_of_set_power_series) | 30 | — | — | not measured (27/30 cases accepted) | — |
| [exp_of_set_power_series](https://judge.yosupo.jp/problem/exp_of_set_power_series) | 13 | 2673.4 | 1944.1 | 1.38× | no |
| [polynomial_composite_set_power_series](https://judge.yosupo.jp/problem/polynomial_composite_set_power_series) | 18 | 2039.6 | 581.6 | 3.51× | no |

### Enumerative Combinatorics

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [factorial](https://judge.yosupo.jp/problem/factorial) | 7 | 16.3 | 11.8 | 1.38× | yes |
| [many_factorials](https://judge.yosupo.jp/problem/many_factorials) | 12 | 1267.0 | 506.8 | 2.50× | no |
| [montmort_number_mod](https://judge.yosupo.jp/problem/montmort_number_mod) | 10 | 33.7 | 25.3 | 1.33× | yes |
| [bell_number](https://judge.yosupo.jp/problem/bell_number) | 11 | 313.5 | 246.8 | 1.27× | yes |
| [binomial_coefficient](https://judge.yosupo.jp/problem/binomial_coefficient) | 30 | 381.6 | 296.0 | 1.29× | yes |
| [prefix_sum_of_binomial_coefficient](https://judge.yosupo.jp/problem/prefix_sum_of_binomial_coefficient) | 19 | 345.2 | 272.5 | 1.27× | yes |
| [binomial_coefficient_prime_mod](https://judge.yosupo.jp/problem/binomial_coefficient_prime_mod) | 20 | 349.4 | 324.4 | 1.08× | yes |
| [q_binomial_coefficient_prime_mod](https://judge.yosupo.jp/problem/q_binomial_coefficient_prime_mod) | 30 | 500.9 | 326.5 | 1.53× | no |
| [partition_function](https://judge.yosupo.jp/problem/partition_function) | 11 | 409.5 | 217.3 | 1.88× | no |
| [stirling_number_of_the_first_kind](https://judge.yosupo.jp/problem/stirling_number_of_the_first_kind) | 10 | 224.6 | 126.0 | 1.78× | no |
| [stirling_number_of_the_first_kind_fixed_k](https://judge.yosupo.jp/problem/stirling_number_of_the_first_kind_fixed_k) | 14 | 1520.0 | 806.2 | 1.89× | no |
| [stirling_number_of_the_second_kind](https://judge.yosupo.jp/problem/stirling_number_of_the_second_kind) | 10 | 171.4 | 97.8 | 1.75× | no |
| [stirling_number_of_the_second_kind_fixed_k](https://judge.yosupo.jp/problem/stirling_number_of_the_second_kind_fixed_k) | 14 | 1493.6 | 809.6 | 1.84× | no |
| [stirling_number_of_the_first_kind_small_p_large_n](https://judge.yosupo.jp/problem/stirling_number_of_the_first_kind_small_p_large_n) | 20 | 178.8 | 126.7 | 1.41× | yes |
| [stirling_number_of_the_second_kind_small_p_large_n](https://judge.yosupo.jp/problem/stirling_number_of_the_second_kind_small_p_large_n) | 20 | 182.4 | 108.4 | 1.68× | no |
| [sharp_p_subset_sum](https://judge.yosupo.jp/problem/sharp_p_subset_sum) | 24 | 1060.7 | 572.5 | 1.85× | no |
| [number_of_subsequences](https://judge.yosupo.jp/problem/number_of_subsequences) | 16 | 35.5 | 31.8 | 1.11× | yes |
| [number_of_increasing_sequences_between_two_sequences](https://judge.yosupo.jp/problem/number_of_increasing_sequences_between_two_sequences) | 17 | 2244.3 | 1003.6 | 2.24× | no |

### Linear Algebra

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [matrix_product](https://judge.yosupo.jp/problem/matrix_product) | 22 | 931.8 | 748.6 | 1.24× | yes |
| [matrix_product_mod_2](https://judge.yosupo.jp/problem/matrix_product_mod_2) | 26 | 1384.5 | 231.9 | 5.97× | no |
| [pow_of_matrix](https://judge.yosupo.jp/problem/pow_of_matrix) | 43 | 554.0 | 348.3 | 1.59× | no |
| [matrix_det](https://judge.yosupo.jp/problem/matrix_det) | 25 | 107.8 | 44.0 | 2.45× | no |
| [matrix_det_arbitrary_mod](https://judge.yosupo.jp/problem/matrix_det_arbitrary_mod) | 20 | 199.1 | 132.6 | 1.50× | no |
| [matrix_det_mod_2](https://judge.yosupo.jp/problem/matrix_det_mod_2) | 36 | 212.1 | 141.4 | 1.50× | yes |
| [sparse_matrix_det](https://judge.yosupo.jp/problem/sparse_matrix_det) | 24 | 186.5 | 145.9 | 1.28× | yes |
| [matrix_rank](https://judge.yosupo.jp/problem/matrix_rank) | 36 | 193.1 | 101.7 | 1.90× | no |
| [matrix_rank_mod_2](https://judge.yosupo.jp/problem/matrix_rank_mod_2) | 35 | 832.5 | 795.0 | 1.05× | yes |
| [system_of_linear_equations](https://judge.yosupo.jp/problem/system_of_linear_equations) | 27 | 562.2 | 100.7 | 5.58× | no |
| [system_of_linear_equations_mod_2](https://judge.yosupo.jp/problem/system_of_linear_equations_mod_2) | 36 | 312.9 | 220.0 | 1.42× | yes |
| [inverse_matrix](https://judge.yosupo.jp/problem/inverse_matrix) | 26 | 412.2 | 210.0 | 1.96× | no |
| [inverse_matrix_mod_2](https://judge.yosupo.jp/problem/inverse_matrix_mod_2) | 37 | 409.6 | 345.6 | 1.19× | yes |
| [adjugate_matrix](https://judge.yosupo.jp/problem/adjugate_matrix) | 44 | 2433.1 | 405.3 | 6.00× | no |
| [characteristic_polynomial](https://judge.yosupo.jp/problem/characteristic_polynomial) | 28 | 570.8 | 147.9 | 3.86× | no |
| [hafnian_of_matrix](https://judge.yosupo.jp/problem/hafnian_of_matrix) | 11 | 2403.8 | 886.9 | 2.71× | no |
| [intersection_of_f2_vector_spaces](https://judge.yosupo.jp/problem/intersection_of_f2_vector_spaces) | 17 | 469.6 | 405.1 | 1.16× | yes |

### String

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [zalgorithm](https://judge.yosupo.jp/problem/zalgorithm) | 29 | 22.4 | 11.1 | 2.02× | no |
| [enumerate_palindromes](https://judge.yosupo.jp/problem/enumerate_palindromes) | 24 | 41.0 | 20.7 | 1.98× | yes |
| [suffixarray](https://judge.yosupo.jp/problem/suffixarray) | 50 | 103.9 | 46.7 | 2.22× | no |
| [number_of_substrings](https://judge.yosupo.jp/problem/number_of_substrings) | 24 | 124.4 | 51.2 | 2.43× | no |
| [runenumerate](https://judge.yosupo.jp/problem/runenumerate) | 24 | 281.4 | 148.9 | 1.89× | no |
| [prefix_substring_lcs](https://judge.yosupo.jp/problem/prefix_substring_lcs) | 11 | 66.0 | 57.5 | 1.15× | yes |
| [lyndon_factorization](https://judge.yosupo.jp/problem/lyndon_factorization) | 23 | 10.2 | 8.6 | 1.20× | yes |
| [longest_common_substring](https://judge.yosupo.jp/problem/longest_common_substring) | 28 | 393.2 | 126.7 | 3.10× | no |
| [eertree](https://judge.yosupo.jp/problem/eertree) | 24 | 377.0 | 166.1 | 2.27× | no |
| [palindromes_in_deque](https://judge.yosupo.jp/problem/palindromes_in_deque) | 24 | 267.6 | 96.4 | 2.77× | no |
| [wildcard_pattern_matching](https://judge.yosupo.jp/problem/wildcard_pattern_matching) | 19 | 710.5 | 367.8 | 1.93× | no |

### Geometry

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [sort_points_by_argument](https://judge.yosupo.jp/problem/sort_points_by_argument) | 21 | 51.4 | 27.1 | 1.90× | yes |
| [static_convex_hull](https://judge.yosupo.jp/problem/static_convex_hull) | 25 | 147.6 | 73.2 | 2.02× | no |
| [count_points_in_triangle](https://judge.yosupo.jp/problem/count_points_in_triangle) | 10 | 363.2 | 129.3 | 2.81× | no |
| [closest_pair](https://judge.yosupo.jp/problem/closest_pair) | 29 | 1467.1 | 111.7 | 13.13× | no |
| [furthest_pair](https://judge.yosupo.jp/problem/furthest_pair) | 46 | 135.4 | 79.7 | 1.70× | no |
| [convex_layers](https://judge.yosupo.jp/problem/convex_layers) | 21 | 2116.3 | 1474.4 | 1.44× | no |
| [manhattanmst](https://judge.yosupo.jp/problem/manhattanmst) | 16 | 775.8 | 203.9 | 3.80× | no |
| [euclidean_mst](https://judge.yosupo.jp/problem/euclidean_mst) | 29 | 8974.6 | 2319.3 | 3.87× | no |

### Big Integer

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [addition_of_big_integers](https://judge.yosupo.jp/problem/addition_of_big_integers) | 22 | 105.7 | 22.7 | 4.65× | no |
| [multiplication_of_big_integers](https://judge.yosupo.jp/problem/multiplication_of_big_integers) | 20 | 415.4 | 122.1 | 3.40× | no |
| [division_of_big_integers](https://judge.yosupo.jp/problem/division_of_big_integers) | 26 | 2130.0 | 2144.9 | 0.99× | yes |
| [addition_of_hex_big_integers](https://judge.yosupo.jp/problem/addition_of_hex_big_integers) | 24 | 83.9 | 26.2 | 3.20× | no |
| [multiplication_of_hex_big_integers](https://judge.yosupo.jp/problem/multiplication_of_hex_big_integers) | 22 | 92.1 | 97.1 | 0.95× | yes |
| [division_of_hex_big_integers](https://judge.yosupo.jp/problem/division_of_hex_big_integers) | 27 | 394.8 | 398.3 | 0.99× | yes |

### Other

| Problem | Cases | Converted (ms) | Handwritten (ms) | Ratio | Target |
|---|---:|---:|---:|---:|:---:|
| [two_sat](https://judge.yosupo.jp/problem/two_sat) | 18 | 430.2 | 176.1 | 2.44× | no |
| [longest_increasing_subsequence](https://judge.yosupo.jp/problem/longest_increasing_subsequence) | 19 | 28.9 | 25.9 | 1.12× | yes |
| [sum_of_exponential_times_polynomial](https://judge.yosupo.jp/problem/sum_of_exponential_times_polynomial) | 20 | 2019.2 | 1255.7 | 1.61× | no |
| [sum_of_exponential_times_polynomial_limit](https://judge.yosupo.jp/problem/sum_of_exponential_times_polynomial_limit) | 10 | 1509.9 | 917.9 | 1.64× | no |
| [find_linear_recurrence](https://judge.yosupo.jp/problem/find_linear_recurrence) | 18 | 184.6 | 96.3 | 1.92× | no |
| [kth_term_of_linearly_recurrent_sequence](https://judge.yosupo.jp/problem/kth_term_of_linearly_recurrent_sequence) | 20 | 1429.9 | 848.6 | 1.69× | no |
| [consecutive_terms_of_linear_recurrent_sequence](https://judge.yosupo.jp/problem/consecutive_terms_of_linear_recurrent_sequence) | 43 | 3859.0 | 2074.2 | 1.86× | no |
