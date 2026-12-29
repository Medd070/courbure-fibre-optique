import numpy as np
from scipy.ndimage import convolve
from skimage.morphology import skeletonize
from skimage.graph import route_through_array


def remove_spurs(skeleton, ends, neighbors):
    # Écarter seulement les petites ramifications qui finissent sur une jonction.
    # Limiter leur longueur à 5 % du squelette et à 18 pixels au maximum.
    limit = min(18, np.count_nonzero(skeleton) // 20)
    padded = np.pad(skeleton, 1)
    branches = []
    for end in ends:
        y, x = end
        previous = None
        branch = []
        while neighbors[y, x] < 3 and len(branch) < limit:
            branch.append((y, x))
            adjacent = np.argwhere(padded[y:y+3, x:x+3]) + (y-1, x-1)
            following = [tuple(p) for p in adjacent
                         if tuple(p) != (y, x) and tuple(p) != previous]
            if not following:
                break
            previous = y, x
            y, x = following[0]
        if branch and neighbors[y, x] >= 3:
            branches.append(branch)

    # Un embranchement long reste ambigu (croisement ou câbles en contact).
    if len(ends) - len(branches) != 2:
        return False
    for branch in branches:
        skeleton[tuple(np.array(branch).T)] = False
    return True


def cable_skeleton(shape):
    # Réduire le câble à une ligne fine.
    skeleton = skeletonize(shape)

    # Compter les huit voisins sans compter le pixel central.
    kernel = np.ones((3, 3), dtype=int)
    kernel[1, 1] = 0
    neighbors = convolve(skeleton.astype(int), kernel, mode="constant")

    # Chaque extrémité a un seul voisin.
    ends = np.argwhere(skeleton & (neighbors == 1))
    if len(ends) > 2 and remove_spurs(skeleton, ends, neighbors):
        neighbors = convolve(skeleton.astype(int), kernel, mode="constant")
        ends = np.argwhere(skeleton & (neighbors == 1))
    if len(ends) != 2:
        # Seconde tentative uniquement si le tracé normal a échoué.
        from scipy.ndimage import binary_fill_holes, label
        from skimage.graph import MCP_Geometric

        # Un trou de quelques pixels peut fermer une boucle près d'un bout.
        holes = binary_fill_holes(shape) & ~shape
        if holes.any():
            ids, _ = label(holes)
            small = np.bincount(ids.ravel()) <= 64
            small[0] = False
            skeleton = skeletonize(shape | small[ids])
            neighbors = convolve(skeleton.astype(int), kernel, mode="constant")
            ends = np.argwhere(skeleton & (neighbors == 1))

        if len(ends) < 2:
            return None, "Il faut deux extrémités visibles"

        # Chercher les deux bouts les plus éloignés le long du squelette.
        # Deux parcours suffisent sur un arbre, même pour un câble en U.
        cost = np.where(skeleton, 1, np.inf)
        graph = MCP_Geometric(cost, fully_connected=True)
        start = tuple(ends[0])
        for _ in range(2):
            distances, _ = graph.find_costs([start])
            lengths = distances[tuple(ends.T)]
            if not np.all(np.isfinite(lengths)):
                return None, "Squelette discontinu"
            end = tuple(ends[np.argmax(lengths)])
            path_start, start = start, end

        path = graph.traceback(end)
        # Ne pas confondre un croisement important avec une petite branche.
        total = np.count_nonzero(skeleton)
        if total - len(path) > min(32, 0.08 * total):
            return None, "Ramifications trop importantes"
        if path_start > end:
            path.reverse()
        return np.asarray(path, dtype=float)[:, ::-1], ""

    # Suivre le squelette du début à la fin.
    start, end = ends
    cost = np.where(skeleton, 1, np.inf)
    path, _ = route_through_array(cost, start, end)

    # Passer de (ligne, colonne) à (x, y).
    points = np.array(path, dtype=float)
    return points[:, ::-1], ""
