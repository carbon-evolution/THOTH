-- 0004: affected vendors/products of each CVE from NVD's CPE configurations (cpe:2.3:<part>:<vendor>:<product>:...),
-- used to link a CVE in the news to the company that makes the product and that company's country.
ALTER TABLE cve_meta ADD COLUMN cpe_vendors text[], ADD COLUMN cpe_products text[];
