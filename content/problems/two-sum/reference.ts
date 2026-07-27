export class Solution {
  twoSum(nums: number[], target: number): number[] {
    const seen = new Map<number, number>();
    for (let i = 0; i < nums.length; i++) {
      const complement = target - nums[i];
      const found = seen.get(complement);
      if (found !== undefined) return [found, i];
      seen.set(nums[i], i);
    }
    return [];
  }
}
