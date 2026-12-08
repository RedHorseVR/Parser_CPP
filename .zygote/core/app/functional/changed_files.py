"""Z 2.19.126.11: ONE place that turns the raw list of changed file names into what a view shows: the real files, and the release cluster (BUILD.txt, VERSION.txt, START_HERE.md and the rest the data
file names) as ONE named group. The Send ZIP bubble and the Send ZIP line read only from here, so they cannot drift apart. Plain Python, no Qt, no nested functions. It knows nothing of core:
the caller gives it the cluster test (core.in_release_cluster), so core can use this module."""


class ChangedFiles:
    """`names` as the diff gave them, `in_cluster(name)` -> True for a release cluster file. `real` keeps the order of the diff; `cluster` is the cluster files, in the same order."""

    def __init__(self, names, in_cluster, show_cluster=True):
        names = list(names or [])
        self.cluster = [one for one in names if in_cluster(one)] if show_cluster else []             # Z 2.19.126.30: a helper's Push request never names the release cluster (it is rebuilt by the merge, never a person's work)
        self.real = [one for one in names if not in_cluster(one)]
        self.hidden = [one for one in names if in_cluster(one)] if not show_cluster else []

    def total(self):
        """How many files changed in all: the real files and the release cluster files."""
        return len(self.real) + len(self.cluster)

    def any(self):
        return bool(self.real or self.cluster)

    def bubble_lines(self, name_lines, cluster_line):
        """The bubble's lines: the names of the real files (name_lines makes them), then ONE line for the cluster."""
        lines = list(name_lines(self.real))
        if self.cluster:
            lines.append('  ' + cluster_line)
        return lines

    def phrase(self, files_phrase, cluster_words):
        """The Send ZIP line's words: the real names, then the cluster as one phrase."""
        parts = [files_phrase(self.real)] if self.real else []
        if self.cluster:
            parts.append(cluster_words)
        return ' and '.join(parts)
