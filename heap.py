"""Min-heap from HW09, reused as NewSender's queue of resend deadlines.

The HW09 code had two flipped comparisons, fixed and marked EDIT 1 and EDIT 2.
Added for new_link.py: push, peek, peek_deadline and pop_due, which store
(deadline, seq, entry) tuples so ties come out in insertion order.
"""


class MinHeap:
    def __init__(self):
        self.heap_array = []
        self._seq = 0
        
    def percolate_up(self, node_index):
        while node_index > 0:
            # compute the parent node's index
            parent_index = (node_index - 1) // 2

            # check for a violation of the min heap property
            if self.heap_array[node_index] >= self.heap_array[parent_index]:   # EDIT 1: <= became >=
                # no violation, so percolate up is done.
                return
            else:
                # swap heap_array[node_index] and heap_array[parent_index]
                temp = self.heap_array[node_index]
                self.heap_array[node_index] = self.heap_array[parent_index]
                self.heap_array[parent_index] = temp

                # continue the loop from the parent node
                node_index = parent_index



    def percolate_down(self, node_index):
        child_index = 2 * node_index + 1
        value = self.heap_array[node_index]

        while child_index < len(self.heap_array):
            # Find the min among the node and all the node's children
            min_value = value
            min_index = -1
            i = 0
            while i < 2 and i + child_index < len(self.heap_array):
                if self.heap_array[i + child_index] < min_value:   # EDIT 2: > became <
                    min_value = self.heap_array[i + child_index]
                    min_index = i + child_index
                i = i + 1

            # check for a violation of the min heap property
            if min_value == value:
                return
            else:
                # swap heap_array[node_index] and heap_array[min_index]
                temp = self.heap_array[node_index]
                self.heap_array[node_index] = self.heap_array[min_index]
                self.heap_array[min_index] = temp

                # continue loop from the min index node
                node_index = min_index
                child_index = 2 * node_index + 1



    def insert(self, value):
        # add the new value to the end of the array.
        self.heap_array.append(value)

        # percolate up from the last index to restore heap property.
        self.percolate_up(len(self.heap_array) - 1)
        
    def remove(self):
        # save the min value from the root of the heap.
        min_value = self.heap_array[0]

        # move the last item in the array into index 0.
        replace_value = self.heap_array.pop()
        if len(self.heap_array) > 0:
            self.heap_array[0] = replace_value

            # percolate down to restore min heap property.
            self.percolate_down(0)

        # return the min value
        return min_value

    
    def __len__(self):
        return len(self.heap_array)

    # --- Resend-deadline API (used by NewSender in new_link.py) ---

    def push(self, deadline, entry):
        # seq breaks ties on equal deadlines, so entry is never compared,
        # and equal deadlines come out in insertion order.
        self.insert((deadline, self._seq, entry))
        self._seq += 1

    def peek(self):
        # O(1): the minimum is always at the root.
        if len(self.heap_array) == 0:
            return None
        return self.heap_array[0]

    def peek_deadline(self):
        # O(1): deadline of the root tuple, or None if empty.
        if len(self.heap_array) == 0:
            return None
        return self.heap_array[0][0]

    def pop_due(self, now):
        # Remove every entry with deadline <= now, smallest deadline first.
        # O(1) when nothing is due, O(k log n) for k due entries.
        due = []
        while len(self.heap_array) > 0 and self.heap_array[0][0] <= now:
            _, _, entry = self.remove()
            due.append(entry)
        return due
