package com.reljicd.controller;

import com.reljicd.exception.NotEnoughProductsInStockException;
import com.reljicd.service.ProductService;
import com.reljicd.service.ShoppingCartService;
import com.reljicd.util.QaBug;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.servlet.ModelAndView;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.YearMonth;
import java.util.ArrayList;
import java.util.List;

@Controller
public class ShoppingCartController {

    private final ShoppingCartService shoppingCartService;

    private final ProductService productService;

    @Autowired
    public ShoppingCartController(ShoppingCartService shoppingCartService, ProductService productService) {
        this.shoppingCartService = shoppingCartService;
        this.productService = productService;
    }

    @GetMapping("/shoppingCart")
    public ModelAndView shoppingCart() {
        ModelAndView modelAndView = new ModelAndView("/shoppingCart");
        modelAndView.addObject("products", shoppingCartService.getProductsInCart());
        modelAndView.addObject("total", shoppingCartService.getTotal().toString());
        return modelAndView;
    }

    @GetMapping("/shoppingCart/addProduct/{productId}")
    public ModelAndView addProductToCart(@PathVariable("productId") Long productId) {
        productService.findById(productId).ifPresent(shoppingCartService::addProduct);
        return shoppingCart();
    }

    @GetMapping("/shoppingCart/removeProduct/{productId}")
    public ModelAndView removeProductFromCart(@PathVariable("productId") Long productId) {
        productService.findById(productId).ifPresent(shoppingCartService::removeProduct);
        return shoppingCart();
    }

    @GetMapping("/shoppingCart/checkout")
    public ModelAndView payment() {
        if (shoppingCartService.getProductsInCart().isEmpty()) {
            return shoppingCart();
        }
        ModelAndView modelAndView = new ModelAndView("/payment");
        BigDecimal total = shoppingCartService.getTotal();
        if (QaBug.on("t06")) {
            total = total.multiply(new BigDecimal("1.10")).setScale(2, RoundingMode.HALF_UP);
        }
        modelAndView.addObject("total", total.toString());
        return modelAndView;
    }

    /**
     * Fake payment step: any well-formed card details are accepted, nothing is processed.
     */
    @PostMapping("/shoppingCart/checkout")
    public ModelAndView checkout(@RequestParam("cardName") String cardName,
                                 @RequestParam("cardNumber") String cardNumber,
                                 @RequestParam("expiry") String expiry,
                                 @RequestParam("cvv") String cvv) {
        List<String> errors = new ArrayList<>();
        if (cardName.trim().length() < 2) {
            errors.add("Enter the name on the card.");
        }
        if (QaBug.on("checkout-rejects-spaced-card") && cardNumber.contains(" ")) {
            errors.add("Card number must have 12 to 19 digits.");
        } else if (!cardNumber.matches("[0-9 ]{12,23}") || cardNumber.replace(" ", "").length() < 12
                || cardNumber.replace(" ", "").length() > 19) {
            errors.add("Card number must have 12 to 19 digits.");
        }
        if (!expiry.matches("(0[1-9]|1[0-2])/[0-9]{2}")) {
            errors.add("Expiry date must look like MM/YY.");
        } else if (!QaBug.on("checkout-accepts-past-expiry") && isPast(expiry)) {
            errors.add("Card has expired.");
        }
        if (!cvv.matches("[0-9]{3,4}")) {
            errors.add("CVV must have 3 or 4 digits.");
        }
        if (!errors.isEmpty()) {
            return payment().addObject("errors", errors).addObject("cardName", cardName).addObject("expiry", expiry);
        }
        try {
            shoppingCartService.checkout();
        } catch (NotEnoughProductsInStockException e) {
            return shoppingCart().addObject("outOfStockMessage", e.getMessage());
        }
        return shoppingCart().addObject("successMessage", "Payment accepted. Thank you for your order!");
    }

    private static boolean isPast(String expiry) {
        YearMonth card = YearMonth.of(2000 + Integer.parseInt(expiry.substring(3)), Integer.parseInt(expiry.substring(0, 2)));
        return card.isBefore(YearMonth.now());
    }
}
