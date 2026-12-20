import numpy as np
import pandas as pd
import networkx as nx
import math


def compute_adj_poss(tech, tree):
    ''' 
    for now this is simply 1) out-degree and 2) out-degree divided by in-degree
    '''
    raw = tree.out_degree(tech)
    norm = raw / tree.in_degree(tech) if tree.in_degree(tech) else np.nan
    return raw, norm


def compute_complexity(
        path,
        groups=None,
):
    '''
    takes merged-input file

    complexity score is the sum of unique ancestors, with the lowest value taken for techs
    with more than one recipe

    outputs a complexity score for 1) each individual item and 2) each item within a subset.
    output is a df with each node, its score, its specific ancestors, and its group if supplied

    "groups" must be a dict matching technologies to groups in the same tree you input
    '''
    tree = nx.read_edgelist(path, delimiter=',', create_using=nx.DiGraph)
    techs = set(tree.nodes())

    # CI is the number of unique ancestors
    def score(tech):
        a = set(nx.ancestors(tree, tech))
        return len(a), a

    # apply and record
    data = []
    for tech in techs:
        c, a = score(tech)
        if groups:
            g = groups[tech]
        else:
            g = np.nan
        data.append((tech, c, a, g))
    idx_df = pd.DataFrame(
        data, columns=['Tech', 'Complexity', 'Ancestors', 'Group'])

    # group scores if requested
    if groups:
        group_data = []
        for group in sorted(set(groups.values())):
            scores = idx_df[idx_df['Group'] == group]['Complexity']
            _max = np.max(scores)
            mean = np.mean(scores)
            median = np.median(scores)
            group_data.append((group, _max, mean, median,
                              scores.to_numpy().tolist()))
        group_idx_df = pd.DataFrame(
            group_data, columns=['Group Name', 'Max', 'Mean', 'Median', 'All Scores'])
        return idx_df, group_idx_df

    return idx_df


def compute_depth(
        path,
        groups=None  # TODO
):
    '''
    takes default recipes file

    depth is the maximal pathway of the minimal recipe
    '''
    r = pd.read_csv(path)
    inputs = r.columns[1:]
    # basals are the inputs which are never outputs
    basals = list(set(r[inputs].stack().dropna()) - set(r['result']))
    depth = {b: 0 for b in basals}
    changed = True
    while changed:
        changed = False
        for z, row in zip(r.result, r[inputs].itertuples(index=False)):
            ins = [x for x in row if pd.notna(x)]  # skip blank input columns
            if all(x in depth for x in ins):
                # wait for the deepest ingredient
                d = 1 + max(depth[x] for x in ins)
                if d < depth.get(z, float('inf')):  # keep the easiest recipe
                    depth[z] = d
                    changed = True

    depth_df = pd.DataFrame(list(depth.items()), columns=['Tech', 'Depth'])
    depth_df['Group'] = depth_df['Tech'].map(groups) if groups else np.nan

    if groups:
        group_data = []
        for group in sorted(set(groups.values())):
            scores = depth_df[depth_df['Group'] == group].iloc[:, 1]
            _max = np.max(scores)
            mean = np.mean(scores)
            median = np.median(scores)
            group_data.append((group, _max, mean, median,
                               scores.to_numpy().tolist()))
        group_depth_df = pd.DataFrame(
            group_data, columns=['Group Name', 'Max', 'Mean', 'Median', 'All Scores'])
        return depth_df, group_depth_df

    return depth_df


def compute_assembly(
        path,
        groups=None,
        weighted=False
):
    '''
    takes assembly_edgelist

    assembly index is the sum of joins required for each proximate input

    iteratively assigns scores to every node whose inputs were defined in
    previous step. score = sum input scores + 1
    '''
    tree_df = pd.read_csv(path, header=None, names=[
                          'input', 'output', 'partner'], dtype=str, keep_default_na=False)
    tree = nx.from_pandas_edgelist(tree_df, 'input', 'output', 'partner',
                                   create_using=nx.MultiDiGraph)

    basals = set(t for t, i in tree.in_degree() if i == 0)

    # path_dict contains the score
    # (all items that must be built to make item with cheapest recipe)
    # basals: nothing has to be built therefore empty set
    path_dict = {b: frozenset() for b in basals}

    # join size of the recipe each item was built with
    cost = {}

    # score stored with each path when it is saved, never recomputed
    best_score = {}

    # break each predecessor set into a list of tuples
    # for each in-edge, collect (input, *partners)
    techs = set(tree.nodes())
    combo_dict = {}
    for t in techs:
        in_edges = tree.in_edges(t, data=True)
        # take only the partner from data dict
        in_recipes = ((i, o, d['partner']) for i, o, d in in_edges)
        joins = set()
        # unpack into tuple of k tuples where k is # ingredients
        # same recipe just reordered
        joins.update((i, *p.split('+')) if p else (i,)
                     for i, o, p in in_recipes)
        # merge into one recipe by sorting and deduping
        joins = {tuple(sorted(j)) for j in joins}
        # map tech to its recipe(s)
        combo_dict[t] = joins

    # t + all paths that lead to it from this recipe
    # repeated items are counted just once
    def build(t, combo): return frozenset(
        [t]).union(*(path_dict[x] for x in combo))

    # ========= FORK: WEIGHTED (JOINS COUNT N-1) ==========
    if weighted:
        # joins for one recipe: distinct ingredients - 1, at least 1
        def join_size(combo): return max(len(set(combo)) - 1, 1)

        # score of a path: sum of the join sizes of every item in it
        def score(p): return sum(cost[x] for x in p)

        changed = True
        # repeat full passes...
        while changed:
            # ...until a pass changes nothing
            changed = False
            # every non-starting item (sorted = repeatable)
            for t in sorted(techs - basals):
                # its current path, or None if it has none yet
                curr_best = path_dict.get(t)
                # its current join size and score, or None
                curr_cost = cost.get(t)
                curr_score = best_score.get(t)
                # each recipe for t
                for combo in sorted(combo_dict[t]):
                    # if every ingredient already has a path
                    if all(x in path_dict for x in combo):
                        # {t} + all ingredients' paths for recipe
                        prelim = build(t, combo)
                        # this recipe's join size + everything else in the path
                        prelim_score = join_size(combo) + score(prelim - {t})
                        if curr_best is None or prelim_score < curr_score:
                            # keep the smallest
                            curr_best = prelim
                            curr_cost = join_size(combo)
                            curr_score = prelim_score
                # first path found, or a smaller one
                if curr_best is not None and curr_score != best_score.get(t):
                    path_dict[t] = curr_best
                    cost[t] = curr_cost
                    best_score[t] = curr_score
                    # so do another pass
                    changed = True

    # ========= FORK: UNWEIGHTED (JOINS COUNT ONCE) =========
    else:
        changed = True
        # repeat full passes...
        while changed:
            # ...until a pass changes nothing
            changed = False
            # every non-starting item (sorted = repeatable)
            for t in sorted(techs - basals):
                # its current path, or None if it has none yet
                curr_best = path_dict.get(t)
                # each recipe for t
                for combo in sorted(combo_dict[t]):
                    # if every ingredient already has a path
                    if all(x in path_dict for x in combo):
                        # {t} + all ingredients' paths for recipe
                        prelim = build(t, combo)
                        if curr_best is None or len(prelim) < len(curr_best):
                            # keep the smallest
                            curr_best = prelim
                if curr_best is not None and curr_best != path_dict.get(t):
                    # first path found, or a smaller one
                    path_dict[t] = curr_best
                    # so do another pass
                    changed = True

    idx_df = pd.DataFrame([(t, best_score.get(t, 0) if weighted else len(p), *compute_adj_poss(t, tree)) for t, p in path_dict.items()],
                          columns=['Tech', 'Assembly Index', 'AP', 'AP Norm'])
    idx_df['Group'] = idx_df['Tech'].map(groups) if groups else np.nan

    if groups:
        group_data = []
        for group in sorted(set(groups.values())):
            scores = idx_df[idx_df['Group'] == group].iloc[:, 1]
            _max = np.max(scores)
            _sum = np.sum(scores)
            # members of this group that are in the tree
            members = [t for t, g in groups.items() if g ==
                       group and t in path_dict]
            # merge every member's path: shared items counted once
            joint_path = frozenset().union(*(path_dict[t] for t in members))
            # weighted: sum of join sizes; unweighted: number of items
            joint_assembly = score(joint_path) if weighted else len(joint_path)
            group_data.append((group, _max, _sum, joint_assembly,
                               scores.to_numpy().tolist()))
        group_idx_df = pd.DataFrame(
            group_data, columns=['Group Name', 'Max', 'Sum', 'JA', 'All Scores'])
        return idx_df, group_idx_df, tree

    return idx_df, tree
