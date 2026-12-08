// features.cpp - one small file with each shape the parser knows
#include <iostream>
#include <vector>
#define LIMIT 10

namespace demo {

class Counter {
public:
    Counter(int start) : value(start) {}
    ~Counter() {}
    int next() {
        value++;
        return value;
    }
private:
    int value;
};

struct Point {
    int x;
    int y;
};

enum Color {
    Red,
    Green,
    Blue
};

}  // namespace demo

int classify(int n) {
    if (n < 0) {
        return -1;
    } else if (n == 0) {
        return 0;
    } else {
        return 1;
    }
}

int main(int argc, char **argv) {
    demo::Counter counter(3);
    std::vector<int> list = {1, 2, 3};
    int total = 0;
    for (int i = 0; i < LIMIT; i++) {
        total += i;
    }
    for (int item : list) {
        total += item;
    }
    while (total > 100) {
        total -= 10;
    }
    do {
        total++;
    } while (total < 5);
    switch (classify(total)) {
    case -1:
        std::cout << "negative" << std::endl;
        break;
    case 0: {
        std::cout << "zero" << std::endl;
        break;
    }
    default:
        std::cout << "positive" << std::endl;
    }
    try {
        counter.next();
    } catch (const std::exception &e) {
        std::cout << e.what() << std::endl;
    }
#ifdef DEBUG
    std::cout << "debug" << std::endl;
#else
    std::cout << "release" << std::endl;
#endif
    int sum = classify(1) +
              classify(2) +
              classify(3);  // a statement over several lines
    return sum;
}
