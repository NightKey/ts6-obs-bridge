#!/usr/bin/env fish

function yes_or_no
  while true
    read -n 1 -P "$argv [Y]/n: " yn
    switch $yn
      case Y y yes ''
        return 0
      case N n no
        echo "Aborted"
        return 1
      case '*'
        echo "Use 'Y' or 'N'"
    end
  end
end

function abort
  git rebase --abort
  exit 1
end

yes_or_no "Was the version number incremented?"; or exit 1
yes_or_no "Master has the correct code?"; or exit 1
yes_or_no "Beta was put to stable?"; or exit 1

git checkout beta; or exit 1
git pull origin beta
git rebase master; or abort
git push origin beta --force-with-lease