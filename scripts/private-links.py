#!/usr/bin/env python3
"""Stops links to Claude chats, projects and sessions before they leave the computer:
everybody can read what is on GitHub, also in old commits.

    scripts/private-links.py                 what is staged, and the commits that aren't on main
    scripts/private-links.py staged          only what is staged
    scripts/private-links.py message FILE    the text of a commit
    scripts/private-links.py push            the commits that git is about to push

The hooks in .githooks run it by themselves once they are turned on, which Claude Code
does at its start and everybody else once: git config core.hooksPath .githooks

It can't see the text of a pull request or a comment. Those are written on GitHub.
"""

import re
import subprocess
import sys

LINK = re.compile(
    r"claude\.ai/\S*[\w-]{16,}"
    r"|\b(?:session|cse|cmsg|chan)_0\w{16,}"
    r"|^\s*Claude-Session:.*"
    r"|claude[-]projects-attribution",
    re.IGNORECASE,
)


def git(*args):
    answer = subprocess.run(["git", *args], capture_output=True)
    if answer.returncode:
        sys.exit(f"private-links: git {args[0]}: {answer.stderr.decode(errors='replace').strip()}")
    return answer.stdout.decode(errors="replace")


def patch(*args):
    # As plain text, whatever the settings here say.
    return git(*args, "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/")


def links(text, where):
    return [f"{where}: {hit[0].strip()}" for line in text.splitlines() if (hit := LINK.search(line))]


def added(changes, where=""):
    """The links in the lines that a patch adds, and in the names of its files."""
    found, path, in_head = [], "", True
    # Not splitlines(), which also cuts a line at a lone carriage return.
    for line in changes.split("\n"):
        if line.startswith("diff --git "):
            in_head, head = True, line
        elif line.startswith("@@"):
            in_head = False
        # Also of files that are empty, not text, or only renamed.
        elif in_head and line.startswith(("new file mode", "rename to ")):
            found += links(head.rsplit(" b/", 1)[-1], f"{where}name of a file")
        elif in_head and line.startswith("+++ "):
            path = line[4:].removeprefix("b/")
            found += links(path, f"{where}name of a file")
        elif not in_head and line.startswith("+"):
            found += links(line[1:], f"{where}{path}")
    return found


def commits(*which):
    found = []
    for commit in git("rev-list", *which).split():
        found += links(git("show", "-s", "--format=%B", commit), f"text of commit {commit[:7]}")
        # -m: also what somebody typed while merging.
        found += added(patch("show", "--format=", "-m", "--first-parent", commit), f"commit {commit[:7]}, ")
    return found


def staged():
    return added(patch("diff", "--cached"))


def message(file):
    with open(file, encoding="utf-8", errors="replace") as f:
        # What git leaves out: the diff that `git commit -v` shows below this line, and comments.
        text = re.split(r"^# -+ >8 -+$", f.read(), flags=re.MULTILINE)[0]
    return links("\n".join(l for l in text.splitlines() if not l.startswith("#")), "text of the commit")


def not_on_main():
    main = subprocess.run(["git", "rev-parse", "-q", "--verify", "origin/main"], capture_output=True)
    return commits("HEAD", "^origin/main") if main.returncode == 0 else []


def pushed():
    found = []
    for line in sys.stdin:
        _, what, name, _ = line.split()
        found += links(name, "name of a branch or tag")
        if not what.strip("0"):  # zeros: it is deleted
            continue
        if git("cat-file", "-t", what).strip() == "tag":
            found += links(git("cat-file", "-p", what), f"text of the tag {name}")
        found += commits(what, "--not", "--remotes")
    return found


def main():
    args = sys.argv[1:]
    if not args:
        found = staged() + not_on_main()
    elif args == ["staged"]:
        # Not the commits before: whoever takes a link out of one has to get past this.
        found = staged()
    elif args[0] == "message" and len(args) == 2:
        found = message(args[1])
    elif args[0] == "push":
        found = pushed()
    else:
        sys.exit(__doc__)
    if found:
        sys.exit("Links to Claude chats or sessions don't go to GitHub. Take these out:\n  " + "\n  ".join(dict.fromkeys(found)))


if __name__ == "__main__":
    main()
