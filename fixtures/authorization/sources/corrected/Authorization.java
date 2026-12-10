public class Authorization {
    public static boolean approve(int limit, int reserved, int amount) {
        return amount <= limit - reserved;
    }
}
