# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/CabbageDevelopment/qasync/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                       |    Stmts |     Miss |   Cover |   Missing |
|--------------------------- | -------: | -------: | ------: | --------: |
| src/qasync/\_\_init\_\_.py |      547 |       59 |     89% |136, 171, 173, 258, 290-292, 296-298, 301, 343-346, 411-419, 498, 570, 738-744, 757, 776-792, 796-806, 810-824, 854-857, 876-877, 880 |
| src/qasync/\_common.py     |       10 |        1 |     90% |        22 |
| src/qasync/\_unix.py       |      140 |       77 |     45% |32, 42, 59, 72-78, 81-108, 111-114, 117-120, 123-139, 142-153, 161, 179-182, 186-192, 220-233 |
| src/qasync/\_windows.py    |      150 |       25 |     83% |19-20, 53, 96-97, 100-101, 104-105, 112-113, 116-117, 120-121, 124-125, 139, 141, 147, 159-164, 167 |
| tests/test\_environment.py |       56 |        0 |    100% |           |
| tests/test\_qeventloop.py  |      706 |       42 |     94% |49, 55-56, 160, 209-213, 273, 332-358, 366, 370, 400-405, 624-625, 671-672, 735, 751, 770, 941 |
| tests/test\_qthreadexec.py |      136 |        0 |    100% |           |
| tests/test\_run.py         |       69 |        0 |    100% |           |
|                  **TOTAL** | **1814** |  **204** | **89%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/CabbageDevelopment/qasync/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/CabbageDevelopment/qasync/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/CabbageDevelopment/qasync/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/CabbageDevelopment/qasync/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2FCabbageDevelopment%2Fqasync%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/CabbageDevelopment/qasync/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.