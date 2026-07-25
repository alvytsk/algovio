class Solution:
    def two_sum(self, nums: list[int], target: int) -> list[int]:
        seen: dict[int, int] = {}
        for index, value in enumerate(nums):
            complement = target - value
            if complement in seen:
                return [seen[complement], index]
            # Insert *after* the lookup, otherwise a value could pair with itself.
            seen[value] = index
        raise ValueError("no valid pair exists, but the problem guarantees one")
