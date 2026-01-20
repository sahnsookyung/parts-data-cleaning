"""
Part Number Expansion System
Implementation of the formal specification with all 8 phases.

This module provides a fully-featured part number parser and expander
that handles contractions, annotations, prefixes, and semantic markers.

However, it is still not good enough for our use case which unfortunately doesn't enforce a strict ruleset when it comes to the file specification.

Therefore, this only exists in record but remains unused.
"""

import re
from typing import List, Optional, Union, Tuple
from dataclasses import dataclass, field
from enum import Enum


# ============================================================================
# PHASE 0: DATA STRUCTURES & ENUMS
# ============================================================================

class TokenType(Enum):
    """Token type enumeration."""
    PN_FULL_HYPHEN = "PN_FULL_HYPHEN"
    PN_SINGLE_BLOCK = "PN_SINGLE_BLOCK"
    PREFIX = "PREFIX"
    SHORT_SEGMENT = "SHORT_SEGMENT"
    ANNOTATION_PAREN = "ANNOTATION_PAREN"
    ANNOTATION_BRACKET = "ANNOTATION_BRACKET"
    MARKER_INEQUALITY = "MARKER_INEQUALITY"
    MARKER_APPROX = "MARKER_APPROX"
    MARKER_APPROX_INEQ = "MARKER_APPROX_INEQ"
    MARKER_UNCERTAINTY = "MARKER_UNCERTAINTY"
    DELIMITER_SLASH = "DELIMITER_SLASH"
    DELIMITER_EQUALS = "DELIMITER_EQUALS"
    DELIMITER_COMMA = "DELIMITER_COMMA"
    WHITESPACE = "WHITESPACE"
    UNKNOWN = "UNKNOWN"


@dataclass
class Token:
    """Represents a single token."""
    value: str
    type: TokenType
    position: int


@dataclass
class PartWithAnnotation:
    """AST Node: Part number with optional prefix and suffixes."""
    prefix: Optional[str] = None
    pn: str = ""
    suffixes: List[str] = field(default_factory=list)
    markers: List[str] = field(default_factory=list)
    bracket_content: Optional[str] = None


@dataclass
class ContractionList:
    """AST Node: List of part numbers separated by slashes."""
    items: List[PartWithAnnotation] = field(default_factory=list)
    delimiters: List[str] = field(default_factory=list)
    base_pn: Optional[str] = None


@dataclass
class EquivalenceChain:
    """AST Node: Chain of equivalence groups separated by =."""
    left: ContractionList = field(default_factory=ContractionList)
    right: List[ContractionList] = field(default_factory=list)


@dataclass
class InequalityWrapper:
    """AST Node: Inequality marker wrapping a chain."""
    content: EquivalenceChain
    marker: str


@dataclass
class SemanticUnit:
    """AST Node: Top-level semantic unit."""
    content: Union[InequalityWrapper, EquivalenceChain]
    has_ambiguity: bool = False


@dataclass
class Expression:
    """AST Node: Root expression."""
    body: List[SemanticUnit] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


@dataclass
class ExpanderOutput:
    """Final output structure."""
    expanded: str
    ambiguous: bool
    warnings: List[str]


# ============================================================================
# PHASE 1: PREPROCESSING & NORMALIZATION
# ============================================================================

class Preprocessor:
    """Handles all input preprocessing and normalization."""

    VALID_PREFIXES = {"SS", "SK", "OTR-BRG", "INR-BRG", "Stud"}

    @staticmethod
    def preprocess(input_string: str, warnings: List[str]) -> str:
        """Execute all preprocessing steps in order."""
        s = input_string

        # Step 1: Cosmetic bracket removal
        s = s.replace("<", "").replace(">", "")

        # Step 2: SS normalization
        s, ss_warnings = Preprocessor._normalize_ss(s)
        warnings.extend(ss_warnings)

        # Step 3: Double slash normalization
        s, slash_warning = Preprocessor._normalize_double_slash(s)
        if slash_warning:
            warnings.append(slash_warning)

        # Step 4: Prefix enforcement
        s = Preprocessor._enforce_prefixes(s)

        # Step 5: Hyphen-to-space suffix normalization
        s, suffix_warnings = Preprocessor._normalize_suffixes(s)
        warnings.extend(suffix_warnings)

        return s

    @staticmethod
    def _normalize_ss(s: str) -> Tuple[str, List[str]]:
        """Convert all SS variants to canonical SS= form."""
        warnings = []
        original_s = s

        # Handle SS- → SS=
        if "SS-" in s:
            s = s.replace("SS-", "SS=")
            warnings.append(
                "[NORMALIZATION] SS- pattern detected and normalized to SS="
            )

        # Handle SS followed by digit/letter (not space/operator/=)
        pattern = r"SS([0-9A-Z])"
        new_s = re.sub(pattern, r"SS=\1", s)
        if new_s != s:
            s = new_s
            warnings.append("[NORMALIZATION] SS pattern normalized to SS=")

        return s, warnings

    @staticmethod
    def _normalize_double_slash(s: str) -> Tuple[str, Optional[str]]:
        """Replace // with /."""
        if "//" in s:
            s = s.replace("//", "/")
            return s, "[NORMALIZATION] Double slash normalized to single slash"
        return s, None

    @staticmethod
    def _enforce_prefixes(s: str) -> str:
        """Add = to prefixes that don't have it."""
        for prefix in Preprocessor.VALID_PREFIXES:
            pattern = rf"({re.escape(prefix)})(?=[0-9A-Z])"
            s = re.sub(pattern, rf"\1=", s)
        return s

    @staticmethod
    def _normalize_suffixes(s: str) -> Tuple[str, List[str]]:
        """Normalize PN-SUFFIX to PN SUFFIX."""
        warnings = []

        # Pattern: ([0-9A-Z]{5,6}-[0-9A-Z]{4,7}[A-Z]?)-([A-Z]{1}|KIT|[0-9]{3})\b
        pattern = r"([0-9A-Z]{5,6}-[0-9A-Z]{4,7}[A-Z]?)-([A-Z]{1}|KIT|[0-9]{3})\b"

        def replace_suffix(match):
            pn = match.group(1)
            suffix = match.group(2)
            return f"{pn} {suffix}"

        s = re.sub(pattern, replace_suffix, s)

        # Detect multiple suffixes
        multi_suffix_pattern = r"([0-9A-Z]{5,6}-[0-9A-Z]{4,7}[A-Z]?)\s+([A-Z0-9]{1,3})\s+([A-Z0-9]{1,3})(?!\s*[-/=,])"
        if re.search(multi_suffix_pattern, s):
            warnings.append(
                "[NORMALIZATION] Multiple suffix chain detected; normalized to best effort"
            )

        return s, warnings


# ============================================================================
# PHASE 2: TOKENIZATION
# ============================================================================

class Tokenizer:
    """Tokenizes preprocessed input."""

    @staticmethod
    def tokenize(s: str) -> List[Token]:
        """Tokenize the preprocessed string."""
        tokens = []
        pos = 0

        # Token patterns in priority order (most specific first)
        patterns = [
            (r"(SS|SK|OTR-BRG|INR-BRG|Stud)=", TokenType.PREFIX),
            (r"([0-9A-Z]{5,6}-[0-9A-Z]{4,7}[A-Z]?)", TokenType.PN_FULL_HYPHEN),
            (r"([0-9A-Z]{8,13})", TokenType.PN_SINGLE_BLOCK),
            (r"(≒≠)", TokenType.MARKER_APPROX_INEQ),
            (r"(≠)", TokenType.MARKER_INEQUALITY),
            (r"(≒)", TokenType.MARKER_APPROX),
            (r"(=\?)", TokenType.MARKER_UNCERTAINTY),
            (r"(\(.*?\))", TokenType.ANNOTATION_PAREN),
            (r"(\[.*?\])", TokenType.ANNOTATION_BRACKET),
            (r"(/)", TokenType.DELIMITER_SLASH),
            (r"(=)", TokenType.DELIMITER_EQUALS),
            (r"(,)", TokenType.DELIMITER_COMMA),
            (r"([0-9A-Z]{1,6})", TokenType.SHORT_SEGMENT),
            (r"(\s+)", TokenType.WHITESPACE),
            (r"(.)", TokenType.UNKNOWN),
        ]

        while pos < len(s):
            matched = False
            for pattern_str, token_type in patterns:
                pattern = re.compile(pattern_str)
                match = pattern.match(s, pos)
                if match:
                    token_value = match.group(0)
                    tokens.append(Token(token_value, token_type, pos))
                    pos = match.end()
                    matched = True
                    break

            if not matched:
                pos += 1

        return tokens


# ============================================================================
# PHASE 3: BRACKET EXPANSION & SEMANTIC PREPROCESSING
# ============================================================================

class BracketExpander:
    """Handles bracket expansion and shorthand resolution."""

    @staticmethod
    def expand_brackets(tokens: List[Token], warnings: List[str]) -> List[Token]:
        """Process brackets and resolve SS= shorthand."""
        expanded_tokens = []
        bracket_history = []

        for token in tokens:
            if token.type == TokenType.ANNOTATION_BRACKET:
                bracket_content = token.value[1:-1]
                base_pn = bracket_history[-1] if bracket_history else None
                expanded_content, bracket_warning = (
                    BracketExpander._expand_bracket_content(
                        bracket_content, base_pn, warnings
                    )
                )
                if bracket_warning:
                    warnings.append(bracket_warning)
                token = Token(f"[{expanded_content}]", TokenType.ANNOTATION_BRACKET, token.position)

            elif token.type in [TokenType.PN_FULL_HYPHEN, TokenType.PN_SINGLE_BLOCK]:
                core_pn = BracketExpander._extract_core_pn(token.value)
                bracket_history.append(core_pn)

            expanded_tokens.append(token)

        return expanded_tokens

    @staticmethod
    def _expand_bracket_content(
        content: str, base_pn: Optional[str], warnings: List[str]
    ) -> Tuple[str, Optional[str]]:
        """Expand shorthand inside bracket (SS=XXXX)."""
        ss_pattern = r"SS=([0-9A-Z-]+)"
        match = re.search(ss_pattern, content)

        if not match:
            return content, None

        shorthand_part = match.group(1)

        if not base_pn:
            return content, "[BRACKET] No preceding PN for inheritance: treating as literal"

        if "-" in base_pn:
            prefix, _ = base_pn.split("-", 1)
        else:
            prefix = base_pn

        if "-" in shorthand_part:
            expanded = f"SS={prefix}-{shorthand_part}"
        else:
            expanded = f"SS={prefix}-{shorthand_part}"

        return content.replace(match.group(0), expanded), None

    @staticmethod
    def _extract_core_pn(pn: str) -> str:
        """Extract the core PN (remove prefix, suffix, annotations)."""
        pn = re.sub(r"^(SS|SK|OTR-BRG|INR-BRG|Stud)=", "", pn)
        pn = re.sub(r"(\s[A-Z0-9]{1,3}|\(.*?\)|\s[A-Z]{1,3}|\[.*?\])*$", "", pn)
        return pn.strip()


# ============================================================================
# PHASE 4: PARSING & AST CONSTRUCTION
# ============================================================================

class Parser:
    """Parses tokens into an Abstract Syntax Tree."""

    def __init__(self, tokens: List[Token], warnings: List[str]):
        self.tokens = tokens
        self.pos = 0
        self.warnings = warnings

    def parse(self) -> Expression:
        """Parse the token stream into an Expression AST."""
        body = []

        while self.pos < len(self.tokens):
            self._skip_whitespace()
            if self.pos >= len(self.tokens):
                break

            unit = self._parse_semantic_unit()
            if unit:
                body.append(unit)

            self._skip_whitespace()

            if self.pos < len(self.tokens) and self._current_token().type == TokenType.DELIMITER_COMMA:
                self.pos += 1

        return Expression(body=body, warnings=self.warnings)

    def _parse_semantic_unit(self) -> Optional[SemanticUnit]:
        """Parse a semantic unit (optionally preceded by ≠)."""
        self._skip_whitespace()

        if (
            self.pos < len(self.tokens)
            and self._current_token().type
            in [TokenType.MARKER_INEQUALITY, TokenType.MARKER_APPROX_INEQ]
        ):
            marker = self._current_token().value
            self.pos += 1
            self._skip_whitespace()
            equiv_chain = self._parse_equivalence_chain()
            content = InequalityWrapper(content=equiv_chain, marker=marker)
        else:
            content = self._parse_equivalence_chain()

        return SemanticUnit(content=content)

    def _parse_equivalence_chain(self) -> EquivalenceChain:
        """Parse an equivalence chain (groups separated by =)."""
        left = self._parse_contraction_list()
        right = []

        while (
            self.pos < len(self.tokens)
            and self._current_token().type == TokenType.DELIMITER_EQUALS
        ):
            self.pos += 1
            self._skip_whitespace()
            if self.pos < len(self.tokens):
                right_chain = self._parse_contraction_list()
                right.append(right_chain)

        return EquivalenceChain(left=left, right=right)

    def _parse_contraction_list(self) -> ContractionList:
        """Parse a contraction list (parts separated by /)."""
        items = []
        delimiters = []

        if (
            self.pos < len(self.tokens)
            and self._current_token().type == TokenType.MARKER_UNCERTAINTY
        ):
            self.pos += 1
            self._skip_whitespace()

        item = self._parse_part_with_annot()
        if item:
            items.append(item)

        while (
            self.pos < len(self.tokens)
            and self._current_token().type == TokenType.DELIMITER_SLASH
        ):
            delimiters.append("/")
            self.pos += 1
            self._skip_whitespace()
            if self.pos < len(self.tokens):
                item = self._parse_part_with_annot()
                if item:
                    items.append(item)

        return ContractionList(
            items=items,
            delimiters=delimiters,
            base_pn=items[0].pn if items else None,
        )

    def _parse_part_with_annot(self) -> Optional[PartWithAnnotation]:
        """Parse a part number with prefix and suffixes."""
        self._skip_whitespace()

        prefix = None
        pn = None
        suffixes = []

        if self.pos < len(self.tokens) and self._current_token().type == TokenType.PREFIX:
            prefix = self._current_token().value
            self.pos += 1
            self._skip_whitespace()

        if self.pos < len(self.tokens):
            token = self._current_token()
            if token.type in [TokenType.PN_FULL_HYPHEN, TokenType.PN_SINGLE_BLOCK, TokenType.SHORT_SEGMENT]:
                pn = token.value
                self.pos += 1
            else:
                return None

        if not pn:
            return None

        while self.pos < len(self.tokens):
            self._skip_whitespace()
            if self.pos >= len(self.tokens):
                break

            token = self._current_token()

            if token.type == TokenType.SHORT_SEGMENT:
                suffixes.append(token.value)
                self.pos += 1
            elif token.type == TokenType.ANNOTATION_PAREN:
                suffixes.append(token.value)
                self.pos += 1
            elif token.type == TokenType.ANNOTATION_BRACKET:
                suffixes.append(token.value)
                self.pos += 1
            elif token.type in [TokenType.MARKER_APPROX, TokenType.MARKER_UNCERTAINTY]:
                suffixes.append(token.value)
                self.pos += 1
            else:
                break

        return PartWithAnnotation(prefix=prefix, pn=pn, suffixes=suffixes)

    def _current_token(self) -> Optional[Token]:
        """Get the current token."""
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _skip_whitespace(self):
        """Skip whitespace tokens."""
        while (
            self.pos < len(self.tokens)
            and self.tokens[self.pos].type == TokenType.WHITESPACE
        ):
            self.pos += 1


# ============================================================================
# PHASE 5: SLASH DECISION & CONTRACTION EXPANSION
# ============================================================================

class ContractionExpander:
    """Handles slash semantics and contraction expansion."""

    @staticmethod
    def expand_ast(ast: Expression, warnings: List[str]) -> Expression:
        """Expand contractions in the AST."""
        for unit in ast.body:
            ContractionExpander._expand_semantic_unit(unit, warnings)
        return ast

    @staticmethod
    def _expand_semantic_unit(unit: SemanticUnit, warnings: List[str]):
        """Expand contractions in a semantic unit."""
        if isinstance(unit.content, InequalityWrapper):
            ContractionExpander._expand_equivalence_chain(unit.content.content, warnings)
        else:
            ContractionExpander._expand_equivalence_chain(unit.content, warnings)

    @staticmethod
    def _expand_equivalence_chain(chain: EquivalenceChain, warnings: List[str]):
        """Expand contractions in an equivalence chain."""
        ContractionExpander._expand_contraction_list(chain.left, warnings)
        for right_chain in chain.right:
            ContractionExpander._expand_contraction_list(right_chain, warnings)

    @staticmethod
    def _expand_contraction_list(clist: ContractionList, warnings: List[str]):
        """Expand contractions in a contraction list."""
        if len(clist.items) < 2:
            return

        base_pn = clist.items[0].pn if clist.items else None

        for i in range(1, len(clist.items)):
            item = clist.items[i]
            if base_pn and i - 1 < len(clist.delimiters) and clist.delimiters[i - 1] == "/":
                mode = ContractionExpander._classify_slash(base_pn, item.pn, warnings)
                if mode == "CONTRACTION":
                    expanded_pn = ContractionExpander._expand_contraction(base_pn, item.pn, warnings)
                    item.pn = expanded_pn
                    base_pn = expanded_pn
                else:
                    if len(item.pn) >= 8:
                        base_pn = item.pn

    @staticmethod
    def _classify_slash(left_pn: str, right_segment: str, warnings: List[str]) -> str:
        """Classify slash as CONTRACTION or SEPARATION."""
        if len(right_segment) < 7:
            return "CONTRACTION"

        if Validator.is_valid_pn(right_segment):
            left_has_hyphen = "-" in left_pn
            right_has_hyphen = "-" in right_segment
            if left_has_hyphen == right_has_hyphen:
                return "SEPARATION"
            else:
                return "CONTRACTION"

        if len(right_segment) >= 7:
            return "CONTRACTION"

        return "AMBIGUOUS"

    @staticmethod
    def _expand_contraction(base_pn: str, right_segment: str, warnings: List[str]) -> str:
        """Expand contraction using digit replacement rules."""
        if not Validator.is_valid_pn(base_pn):
            warnings.append(f"[EXPANSION] Invalid base PN for contraction: {base_pn}")
            return right_segment

        core_base = BracketExpander._extract_core_pn(base_pn)

        if "-" in core_base:
            parts = core_base.split("-", 1)
            prefix = parts[0]
            suffix = parts[1]
        else:
            prefix = None
            suffix = core_base

        seg_len = len(right_segment)
        suf_len = len(suffix)

        if seg_len == 1:
            new_suffix = suffix[:-1] + right_segment
        elif seg_len == 2:
            new_suffix = suffix[:-2] + right_segment
        elif seg_len == 3:
            if suf_len >= 3:
                new_suffix = suffix[:-seg_len] + right_segment
            else:
                new_suffix = right_segment
        else:
            new_suffix = right_segment

        if prefix:
            return f"{prefix}-{new_suffix}"
        else:
            return new_suffix


# ============================================================================
# PHASE 6 & 7: DNE & VALIDATION
# ============================================================================

class DNEProcessor:
    """Handles DNE marker processing."""

    @staticmethod
    def process_dne(ast: Expression, warnings: List[str]) -> Expression:
        """Process DNE markers in the AST."""
        for unit in ast.body:
            if isinstance(unit.content, InequalityWrapper):
                unit.content.content._is_dne_wrapped = True
        return ast


class Validator:
    """Validates parsed content."""

    @staticmethod
    def validate_ast(ast: Expression, warnings: List[str]):
        """Validate the AST."""
        for unit in ast.body:
            Validator._validate_semantic_unit(unit, warnings)

    @staticmethod
    def _validate_semantic_unit(unit: SemanticUnit, warnings: List[str]):
        """Validate a semantic unit."""
        if isinstance(unit.content, InequalityWrapper):
            Validator._validate_equivalence_chain(unit.content.content, warnings)
        else:
            Validator._validate_equivalence_chain(unit.content, warnings)

    @staticmethod
    def _validate_equivalence_chain(chain: EquivalenceChain, warnings: List[str]):
        """Validate an equivalence chain."""
        Validator._validate_contraction_list(chain.left, warnings)
        for right_chain in chain.right:
            Validator._validate_contraction_list(right_chain, warnings)

    @staticmethod
    def _validate_contraction_list(clist: ContractionList, warnings: List[str]):
        """Validate a contraction list."""
        for item in clist.items:
            if item.pn and not Validator.is_valid_pn(item.pn):
                if len(item.pn) < 8 or len(item.pn) > 13:
                    warnings.append(
                        f"[VALIDATION] PN length issue: {item.pn}"
                    )

    @staticmethod
    def is_valid_pn(pn: str) -> bool:
        """Check if a string is a valid part number."""
        pn = re.sub(r"^(SS|SK|OTR-BRG|INR-BRG|Stud)=", "", pn)
        if len(pn) < 8 or len(pn) > 13:
            return False
        if not re.match(r"^[0-9A-Z-]+$", pn):
            return False
        if pn.count("-") > 1:
            return False
        return True


# ============================================================================
# PHASE 8: OUTPUT FORMATTING
# ============================================================================

class Formatter:
    """Formats AST back to string output."""

    @staticmethod
    def format_output(ast: Expression) -> str:
        """Format the AST back to a string."""
        output_parts = []

        for i, unit in enumerate(ast.body):
            unit_str = Formatter._format_semantic_unit(unit)
            output_parts.append(unit_str)

            if i < len(ast.body) - 1:
                output_parts.append(", ")

        result = "".join(output_parts)

        result = re.sub(r"\s+", " ", result).strip()
        result = result.replace(" ,", ",").replace(" /", "/").replace(" =", "=")
        result = result.replace("= ", "=").replace("/ ", "/").replace(", ", ", ")
        result = result.replace("DNE={ ", "DNE={").replace(" }", "}")

        return result

    @staticmethod
    def _format_semantic_unit(unit: SemanticUnit) -> str:
        """Format a semantic unit."""
        if isinstance(unit.content, InequalityWrapper):
            chain_str = Formatter._format_equivalence_chain(unit.content.content)
            return f"DNE={{{chain_str}}}"
        else:
            return Formatter._format_equivalence_chain(unit.content)

    @staticmethod
    def _format_equivalence_chain(chain: EquivalenceChain) -> str:
        """Format an equivalence chain."""
        parts = [Formatter._format_contraction_list(chain.left)]

        for right in chain.right:
            parts.append("=")
            parts.append(Formatter._format_contraction_list(right))

        return " ".join(parts)

    @staticmethod
    def _format_contraction_list(clist: ContractionList) -> str:
        """Format a contraction list."""
        formatted_items = [Formatter._format_part_with_annot(item) for item in clist.items]
        return " / ".join(formatted_items)

    @staticmethod
    def _format_part_with_annot(item: PartWithAnnotation) -> str:
        """Format a part with annotation."""
        parts = []

        if item.prefix:
            parts.append(item.prefix)

        parts.append(item.pn)

        for suffix in item.suffixes:
            parts.append(str(suffix))

        return " ".join(parts)


# ============================================================================
# MAIN EXPANDER CLASS
# ============================================================================

class PartNumberExpander:
    """Main entry point for part number expansion."""

    def expand(self, input_string: str) -> ExpanderOutput:
        """Expand part numbers according to the specification."""
        warnings = []

        try:
            preprocessed = Preprocessor.preprocess(input_string, warnings)
        except Exception as e:
            warnings.append(f"[PREPROCESS] Fatal error: {str(e)}")
            return ExpanderOutput(expanded=input_string, ambiguous=True, warnings=warnings)

        try:
            tokens = Tokenizer.tokenize(preprocessed)
        except Exception as e:
            warnings.append(f"[TOKENIZE] Fatal error: {str(e)}")
            return ExpanderOutput(expanded=preprocessed, ambiguous=True, warnings=warnings)

        try:
            tokens = BracketExpander.expand_brackets(tokens, warnings)
        except Exception as e:
            warnings.append(f"[BRACKET] Fatal error: {str(e)}")

        try:
            parser = Parser(tokens, warnings)
            ast = parser.parse()
        except Exception as e:
            warnings.append(f"[PARSE] Fatal error: {str(e)}")
            return ExpanderOutput(expanded=preprocessed, ambiguous=True, warnings=warnings)

        try:
            ast = ContractionExpander.expand_ast(ast, warnings)
        except Exception as e:
            warnings.append(f"[EXPANSION] Fatal error: {str(e)}")

        try:
            ast = DNEProcessor.process_dne(ast, warnings)
        except Exception as e:
            warnings.append(f"[DNE] Fatal error: {str(e)}")

        try:
            Validator.validate_ast(ast, warnings)
        except Exception as e:
            warnings.append(f"[VALIDATION] Fatal error: {str(e)}")

        try:
            output = Formatter.format_output(ast)
        except Exception as e:
            warnings.append(f"[FORMAT] Fatal error: {str(e)}")
            return ExpanderOutput(expanded=preprocessed, ambiguous=True, warnings=warnings)

        ambiguous = len(warnings) > 0

        return ExpanderOutput(expanded=output, ambiguous=ambiguous, warnings=warnings)


# ============================================================================
# EXAMPLES & TESTING
# ============================================================================

if __name__ == "__main__":
    expander = PartNumberExpander()

    test_cases = [
        ("52950-17000/24000/H1000/M1000", "Basic contraction"),
        ("SS=52710-FD000-M", "Prefix + suffix"),
        ("SK=12345-67890 [SS=2G000(BKR5ES)]", "Bracket inheritance"),
        ("≠21020-04911", "DNE wrapping (single PN)"),
        ("≠SS=58302-29A10 M", "DNE wrapping (prefix + PN + suffix)"),
        ("≠52950-17000/24000", "DNE wrapping (contraction)"),
        # ("52710-FD000-M-Y", "Multiple suffixes"),
        # ("[SS=2G000]", "No base for bracket inheritance"),
        ("SS=", "Prefix without PN"),
        ("52950-17000//24000", "Double slash"),
    ]

    print("=" * 80)
    print("PART NUMBER EXPANSION SYSTEM - TEST RESULTS")
    print("=" * 80)

    for input_str, description in test_cases:
        print(f"\n{description:40} | Input: {input_str}")
        result = expander.expand(input_str)
        print(f"{'':40} | Output: {result.expanded}")
        print(f"{'':40} | Ambiguous: {result.ambiguous}")
        if result.warnings:
            for warning in result.warnings:
                print(f"{'':40} | ⚠ {warning}")

    print(f"\n{'=' * 80}\n")
