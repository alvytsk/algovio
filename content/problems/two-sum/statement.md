Given an array of integers `nums` and an integer `target`, return the **indices of
the two numbers** that add up to `target`.

Each input has exactly one solution, and you may not use the same element twice.
You may return the answer in any order.

## Pattern

The naive approach checks every pair, which costs `O(n^2)`. The interview answer
trades memory for time: walk the array once and, for each value `x`, ask whether
its **complement** `target - x` has already been seen. A hash map from value to
index answers that in `O(1)`, giving `O(n)` time and `O(n)` extra space.

The detail interviewers look for: insert the current value into the map *after*
checking for its complement. Inserting first lets an element pair with itself.

## Follow-up

Can you do it with `O(1)` extra space if `nums` is already sorted? (Two pointers
from both ends — a different pattern, worth recognising as a variant.)
